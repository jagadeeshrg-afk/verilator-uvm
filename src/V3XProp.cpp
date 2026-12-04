// -*- mode: C++; c-file-style: "cc-mode" -*-
//*************************************************************************
// DESCRIPTION: Verilator: Four-state X propagation (--x-prop)
//
// Code available from: https://verilator.org
//
//*************************************************************************
//
// This program is free software; you can redistribute it and/or modify it
// under the terms of either the GNU Lesser General Public License Version 3
// or the Perl Artistic License Version 2.0.
// SPDX-FileCopyrightText: 2026-2026 Wilson Snyder
// SPDX-License-Identifier: LGPL-3.0-only OR Artistic-2.0
//
//*************************************************************************
// V3XProp's Transformations:
//
// Runs after V3LiftExpr, so expressions are pure and may be copied, and
// before V3Unknown, which removes X constants and makes every type two-state.
//
// Each four-state integral variable V gets a mask V__Vxp of the same width;
// a set bit means that bit of V is unknown (X or Z).  An unknown bit of V
// itself is kept at 0.
//
//   Modules instantiated by other modules get a mask port beside each port
//   that has a mask, and each cell a mask pin beside the pin.  The ports of
//   top modules are driven from C++, so they are known.  Variables that are
//   neither continuously driven nor initialized start unknown.
//
//   ASSIGN(lhs, rhs)   -> ASSIGN(lhs, rhs & ~M(rhs)); ASSIGN(M(lhs), M(rhs))
//       M() builds the unknown-bit mask of an expression with the IEEE 1800
//       0/1/X rules for &, |, ^, ~, reductions, ==, !=, ==?, &&, ||, !, ?:,
//       /, %, shifts, selects and concatenation.  Any other operator is all
//       X when an operand has an unknown bit.  A bit or array select past the
//       end of a four-state operand reads X.
//   IF(c)    optimistic:  IF(c && !M(c)); an unknown condition takes the
//                         else branch, as in IEEE 1800
//            pessimistic: IF(M(c)) {each target = X} ELSE IF(c) ...
//   CASE     optimistic:  selector and items become {M, value & ~M}, so they
//                         match as with ===; casez and casex keep the
//                         wildcards of constant items.  In a plain case an
//                         unknown is X, so a z or ? bit of an item matches
//                         nothing.  Items that are not constants are computed
//                         into temporaries before the case.  A casex with
//                         such an item, or a casez with one holding a z, is
//                         left as it is: V3Case has wildcards only in
//                         constant items.
//            pessimistic: an unknown selector or item sets each target to X;
//                         wildcard bits of constants in items are known
//   An IF or CASE with no target that has a mask (only $display, say) is
//   optimistic in both modes.  Until this pass has run, V3Const keeps IFs
//   as written (no ?: merge, no branch swap), so an X condition keeps IF
//   semantics.
//   LOOPTEST(c)        -> LOOPTEST(c && !M(c))
//   @(v)               -> @(v or M(v))
//   $isunknown(e)      -> |M(e)
//   a === b            -> (a & ~M(a)) == (b & ~M(b)) && M(a) == M(b)
//
// Not covered yet: unpacked arrays, class and interface members, function
// and task variables (a call is X when an argument is), Z as its own state,
// case inside and case matches, X in $display, edges to and from X.
//
//*************************************************************************

#include "V3PchAstNoMT.h"  // VL_MT_DISABLED_CODE_UNIT

#include "V3XProp.h"

#include "V3Stats.h"

#include <map>
#include <unordered_set>
#include <vector>

VL_DEFINE_DEBUG_FUNCTIONS;

//######################################################################

namespace {

enum class XPropMode : uint8_t { OFF, OPTIMISTIC, PESSIMISTIC };
XPropMode s_mode = XPropMode::OFF;
bool s_done = false;  // xpropAll has run

// AstNodeModule::user4() kinds
constexpr int MOD_TOP = 1;  // Instantiated by the wrapper; ports are driven from C++
constexpr int MOD_NORMAL = 2;  // Other modules and packages
constexpr int MOD_SKIP = 3;  // Wrapper, interfaces, classes

// AstVar::user2() flags
constexpr int DRV_CONT = 1;  // Continuously driven: assign or output pin
constexpr int DRV_INIT = 2;  // Written by a static initializer

}  // namespace

//######################################################################
// State shared by the passes

class XPropState final {
public:
    // NODE STATE
    //  AstVar::user1p()        -> AstVar*. Mask variable
    //  AstVar::user2()         -> int. DRV_* flags
    //  AstNode::user3()        -> bool. Made here; not instrumented again
    //  AstNodeModule::user4()  -> int. MOD_* kind
    const VNUser1InUse m_inuser1;
    const VNUser2InUse m_inuser2;
    const VNUser3InUse m_inuser3;
    const VNUser4InUse m_inuser4;

    std::unordered_set<const AstNode*> m_done;  // Statements already instrumented
    std::map<FileLine*, FileLine*> m_quietFls;  // FileLine -> copy without lint warnings
    int m_tempNum = 0;  // Next temporary number
    VDouble0 m_statMasks;  // Mask variables made
    VDouble0 m_statAssigns;  // Assignments given a mask
    VDouble0 m_statConds;  // Conditions that may be unknown
    VDouble0 m_statCases;  // Case statements widened or guarded
    VDouble0 m_statTemps;  // Temporaries made
    VDouble0 m_statValues;  // $isunknown, === and !== rewritten

    XPropState() = default;
    ~XPropState() {
        V3Stats::addStat("XProp, mask variables", m_statMasks);
        V3Stats::addStat("XProp, assignments", m_statAssigns);
        V3Stats::addStat("XProp, conditions", m_statConds);
        V3Stats::addStat("XProp, case statements", m_statCases);
        V3Stats::addStat("XProp, temporaries", m_statTemps);
        V3Stats::addStat("XProp, value tests", m_statValues);
    }
};

//######################################################################
// Mask building, shared by the passes

class XPropBase VL_NOT_FINAL : public VNVisitor {
protected:
    XPropState& m_st;  // Shared state

    // STATE - for current visit position (use VL_RESTORER)
    AstNodeModule* m_modp = nullptr;  // Current module
    AstNodeFTask* m_ftaskp = nullptr;  // Current function or task
    AstAlways* m_alwaysp = nullptr;  // Current always block
    AstNodeStmt* m_stmtp = nullptr;  // Statement that temporaries go before
    bool m_continuous = false;  // Under a continuous assignment
    bool m_noTemps = false;  // No statements may be added here
    // Constant bits that are case wildcards, so known: Z in casez items, X and Z in casex
    enum class Wild : uint8_t { NONE, Z, XZ };
    Wild m_wild = Wild::NONE;

    explicit XPropBase(XPropState& st)
        : m_st{st} {}
    ~XPropBase() override = default;

    // METHODS - basics
    static bool pessimistic() { return s_mode == XPropMode::PESSIMISTIC; }
    static AstVar* maskVarOf(const AstVar* varp) {
        return varp ? VN_CAST(varp->user1p(), Var) : nullptr;
    }
    static bool isModuleKind(const AstNodeModule* modp) {
        return modp->user4() == MOD_TOP || modp->user4() == MOD_NORMAL;
    }

    // Copy of a FileLine with the lint warnings the added logic would raise turned off
    FileLine* quietFl(FileLine* flp) {
        const auto it = m_st.m_quietFls.find(flp);
        if (it != m_st.m_quietFls.end()) return it->second;
        FileLine* const newp = new FileLine{flp};
        for (const V3ErrorCode::en code :
             {V3ErrorCode::ALWCOMBORDER, V3ErrorCode::BLKANDNBLK, V3ErrorCode::CASEINCOMPLETE,
              V3ErrorCode::CASEOVERLAP, V3ErrorCode::LATCH, V3ErrorCode::MULTIDRIVEN,
              V3ErrorCode::MULTIDRIVENPROC, V3ErrorCode::UNDRIVEN, V3ErrorCode::UNOPT,
              V3ErrorCode::UNOPTFLAT, V3ErrorCode::UNUSEDSIGNAL}) {
            newp->warnOff(code, true);
        }
        m_st.m_quietFls.emplace(flp, newp);
        m_st.m_quietFls.emplace(newp, newp);
        return newp;
    }

    static AstConst* newConst(FileLine* flp, int width, bool ones) {
        V3Number num{flp, width, 0};
        if (ones) num.setAllBits1();
        return new AstConst{flp, num};
    }
    static AstNodeExpr* orZeros(AstNodeExpr* maskp, FileLine* flp, int width) {
        return maskp ? fitWidth(maskp, width) : newConst(flp, width, false);
    }
    static AstNodeExpr* fitWidth(AstNodeExpr* exprp, int width) {
        if (exprp->width() == width) return exprp;
        FileLine* const flp = exprp->fileline();
        if (exprp->width() < width) return new AstExtend{flp, exprp, width};
        return new AstSel{flp, exprp, 0, width};
    }
    static bool isSimple(const AstNodeExpr* exprp) {
        if (VN_IS(exprp, Const) || VN_IS(exprp, NodeVarRef)) return true;
        if (const AstSel* const selp = VN_CAST(exprp, Sel)) {
            return VN_IS(selp->fromp(), NodeVarRef) && VN_IS(selp->lsbp(), Const);
        }
        return false;
    }
    // True if the expression reads only variables made here (masks, temporaries)
    static bool readsOnlyMade(const AstNodeExpr* exprp) {
        return !exprp->exists(
            [](const AstNodeVarRef* refp) { return !refp->varp() || !refp->varp()->user3(); });
    }
    // Copy of an operand for a mask formula; unknown bits of a constant read as 0
    static AstNodeExpr* valueOf(AstNodeExpr* exprp) {
        if (const AstConst* const constp = VN_CAST(exprp, Const)) {
            if (constp->num().isAnyXZ()) {
                V3Number num{exprp, constp->width()};
                num.opBitsOne(constp->num());
                return new AstConst{exprp->fileline(), num};
            }
        }
        return exprp->cloneTree(false);
    }
    // 1 bit: some bit of the mask is set
    static AstNodeExpr* anyX(AstNodeExpr* maskp) {
        if (maskp->width() == 1) return maskp;
        return new AstRedOr{maskp->fileline(), maskp};
    }
    // 1 bit to all bits
    static AstNodeExpr* spread(AstNodeExpr* bitp, int width) {
        if (width == 1) return bitp;
        FileLine* const flp = bitp->fileline();
        return new AstReplicate{flp, bitp, new AstConst{flp, static_cast<uint32_t>(width)}};
    }
    static AstNodeExpr* orNull(AstNodeExpr* ap, AstNodeExpr* bp) {
        if (!ap) return bp;
        if (!bp) return ap;
        return new AstOr{ap->fileline(), ap, bp};
    }
    // 1 bit: the truth (non-zero) value of an expression
    static AstNodeExpr* truthValue(AstNodeExpr* exprp) {
        AstNodeExpr* const valuep = valueOf(exprp);
        if (valuep->width() == 1) return valuep;
        return new AstRedOr{valuep->fileline(), valuep};
    }

    // METHODS - temporaries
    AstVar* newTempVar(FileLine* flp, int width) {
        AstVar* const varp
            = new AstVar{flp, VVarType::MODULETEMP, "__Vxp_t" + std::to_string(m_st.m_tempNum++),
                         VFlagLogicPacked{}, width};
        varp->user3(true);
        varp->isInternal(true);
        varp->noReset(true);
        varp->trace(false);
        ++m_st.m_statTemps;
        if (m_continuous) {
            varp->isContinuously(true);
            m_modp->addStmtsp(varp);
        } else if (m_ftaskp) {
            varp->funcLocal(true);
            varp->lifetime(VLifetime::AUTOMATIC_EXPLICIT);
            m_ftaskp->prependDeclsp(varp);
        } else {
            varp->lifetime(VLifetime::AUTOMATIC_EXPLICIT);
            m_modp->prependStmtsp(varp);
        }
        return varp;
    }
    // Assign an expression to a new temporary before the current statement
    AstNodeExpr* toTemp(AstNodeExpr* exprp) {
        if (m_noTemps || !m_modp || (!m_continuous && !m_stmtp)) return exprp;
        FileLine* const flp = quietFl(exprp->fileline());
        AstVar* const varp = newTempVar(flp, exprp->width());
        AstVarRef* const lhsp = new AstVarRef{flp, varp, VAccess::WRITE};
        lhsp->user3(true);
        if (m_continuous) {
            AstAssignW* const assp = new AstAssignW{flp, lhsp, exprp};
            assp->user3(true);
            AstAlways* const alwaysp = new AstAlways{assp};
            alwaysp->user3(true);
            m_modp->addStmtsp(alwaysp);
        } else {
            AstAssign* const assp = new AstAssign{flp, lhsp, exprp};
            assp->user3(true);
            m_stmtp->addHereThisAsNext(assp);
        }
        AstVarRef* const refp = new AstVarRef{flp, varp, VAccess::READ};
        refp->user3(true);
        return refp;
    }
    // Make an expression cheap to copy
    AstNodeExpr* share(AstNodeExpr* exprp) {
        if (!exprp || isSimple(exprp)) return exprp;
        return toTemp(exprp);
    }

    // METHODS - masks
    // Reference to the mask of a variable reference; nullptr if the variable has none
    AstNodeVarRef* maskRef(const AstNodeVarRef* refp, const VAccess& access) {
        AstVar* const maskp = maskVarOf(refp->varp());
        if (!maskp) return nullptr;
        FileLine* const flp = quietFl(refp->fileline());
        AstNodeVarRef* newp;
        if (const AstVarXRef* const xrefp = VN_CAST(refp, VarXRef)) {
            AstVarXRef* const newxp = new AstVarXRef{flp, maskp, xrefp->dotted(), access};
            newxp->inlinedDots(xrefp->inlinedDots());
            newp = newxp;
        } else {
            newp = new AstVarRef{flp, maskp, access};
        }
        newp->classOrPackagep(refp->classOrPackagep());
        newp->user3(true);
        return newp;
    }

    // 1 bit: is the truth (non-zero) value of exprp unknown?  Takes maskp
    AstNodeExpr* truthUnknown(AstNodeExpr* exprp, AstNodeExpr* maskp) {
        if (maskp->width() == 1) return maskp;
        FileLine* const flp = maskp->fileline();
        maskp = share(maskp);
        // Unknown when some bit is unknown and no known bit is 1
        AstNodeExpr* const knownOnesp
            = new AstAnd{flp, valueOf(exprp), new AstNot{flp, maskp->cloneTree(false)}};
        return new AstAnd{flp, new AstRedOr{flp, maskp},
                          new AstNot{flp, new AstRedOr{flp, knownOnesp}}};
    }

    // Mask of a & b, or of a | b: unknown unless a known operand decides the bit.
    // With 'truth' the operands are && or || operands and the masks are truthUnknown()
    AstNodeExpr* maskAndOr(FileLine* flp, AstNodeExpr* ap, AstNodeExpr* maskap,
                           AstNodeExpr* bp, AstNodeExpr* maskbp, bool isOr, bool truth) {
        if (!maskap && !maskbp) return nullptr;
        // Operand value, inverted for |, so a known 0 decides the bit in both cases
        const auto valuep = [&](AstNodeExpr* exprp) -> AstNodeExpr* {
            AstNodeExpr* const vp = truth ? truthValue(exprp) : valueOf(exprp);
            if (!isOr) return vp;
            return new AstNot{flp, vp};
        };
        if (!maskbp) return new AstAnd{flp, maskap, valuep(bp)};
        if (!maskap) return new AstAnd{flp, maskbp, valuep(ap)};
        maskap = share(maskap);
        maskbp = share(maskbp);
        AstNodeExpr* const eitherp
            = new AstOr{flp, maskap->cloneTree(false), maskbp->cloneTree(false)};
        AstNodeExpr* const aOpenp = new AstOr{flp, maskap, valuep(ap)};
        AstNodeExpr* const bOpenp = new AstOr{flp, maskbp, valuep(bp)};
        return new AstAnd{flp, new AstAnd{flp, eitherp, aOpenp}, bOpenp};
    }
    // Mask of a == b: unknown when some bit is unknown and no known bit differs
    AstNodeExpr* maskEq(FileLine* flp, AstNodeExpr* ap, AstNodeExpr* maskap, AstNodeExpr* bp,
                        AstNodeExpr* maskbp) {
        if (!maskap && !maskbp) return nullptr;
        const int width = std::max(ap->width(), bp->width());
        AstNodeExpr* maskp = orNull(maskap ? fitWidth(maskap, width) : nullptr,
                                    maskbp ? fitWidth(maskbp, width) : nullptr);
        maskp = share(maskp);
        AstNodeExpr* const diffp
            = new AstAnd{flp,
                         new AstXor{flp, fitWidth(valueOf(ap), width),
                                    fitWidth(valueOf(bp), width)},
                         new AstNot{flp, maskp->cloneTree(false)}};
        return new AstAnd{flp, anyX(maskp), new AstNot{flp, new AstRedOr{flp, diffp}}};
    }
    AstNodeExpr* maskEqWild(FileLine* flp, AstNodeBiop* nodep) {
        // a ==? b: X and Z bits of a constant b match anything
        const AstConst* const constp = VN_CAST(nodep->rhsp(), Const);
        const int width = nodep->lhsp()->width();
        if (!constp || constp->width() != width) return maskOther(nodep);
        AstNodeExpr* maskp = maskOf(nodep->lhsp());
        if (!maskp) return nullptr;
        maskp = share(maskp);
        V3Number care{nodep, width};
        care.opBitsNonXZ(constp->num());
        // Unknown when a compared bit is unknown and no known compared bit differs
        AstNodeExpr* const unknownp = new AstRedOr{
            flp, new AstAnd{flp, maskp->cloneTree(false), new AstConst{flp, care}}};
        AstNodeExpr* const diffp = new AstAnd{
            flp,
            new AstAnd{flp, new AstXor{flp, valueOf(nodep->lhsp()), valueOf(nodep->rhsp())},
                       new AstConst{flp, care}},
            new AstNot{flp, maskp}};
        return new AstAnd{flp, unknownp, new AstNot{flp, new AstRedOr{flp, diffp}}};
    }
    AstNodeExpr* maskReduction(FileLine* flp, AstNodeUniop* nodep, bool isAnd) {
        AstNodeExpr* maskp = maskOf(nodep->lhsp());
        if (!maskp) return nullptr;
        maskp = share(maskp);
        // Unknown when some bit is unknown and no known bit decides: a 1 for |, a 0 for &
        AstNodeExpr* valuep = valueOf(nodep->lhsp());
        if (isAnd) valuep = new AstNot{flp, valuep};
        AstNodeExpr* const decidesp
            = new AstAnd{flp, valuep, new AstNot{flp, maskp->cloneTree(false)}};
        return new AstAnd{flp, anyX(maskp), new AstNot{flp, new AstRedOr{flp, decidesp}}};
    }
    AstNodeExpr* maskLogic(FileLine* flp, AstNodeBiop* nodep, bool isOr) {
        AstNodeExpr* maskap = maskOf(nodep->lhsp());
        AstNodeExpr* maskbp = maskOf(nodep->rhsp());
        if (maskap) maskap = truthUnknown(nodep->lhsp(), maskap);
        if (maskbp) maskbp = truthUnknown(nodep->rhsp(), maskbp);
        return maskAndOr(flp, nodep->lhsp(), maskap, nodep->rhsp(), maskbp, isOr, true);
    }
    AstNodeExpr* maskCond(FileLine* flp, AstCond* nodep) {
        const int width = nodep->width();
        AstNodeExpr* maskcp = maskOf(nodep->condp());
        AstNodeExpr* maskap = maskOf(nodep->thenp());
        AstNodeExpr* maskbp = maskOf(nodep->elsep());
        if (!maskcp && !maskap && !maskbp) return nullptr;
        if (!maskcp) {
            return new AstCond{flp, truthValue(nodep->condp()), orZeros(maskap, flp, width),
                               orZeros(maskbp, flp, width)};
        }
        // Unknown condition: a bit is known when both sides have it known and equal
        AstNodeExpr* unknownp;
        if (pessimistic()) {
            unknownp = newConst(flp, width, true);
        } else {
            maskap = share(maskap);
            maskbp = share(maskbp);
            unknownp = new AstXor{flp, fitWidth(valueOf(nodep->thenp()), width),
                                  fitWidth(valueOf(nodep->elsep()), width)};
            if (maskap) unknownp = new AstOr{flp, unknownp, maskap->cloneTree(false)};
            if (maskbp) unknownp = new AstOr{flp, unknownp, maskbp->cloneTree(false)};
        }
        AstNodeExpr* const knownp
            = new AstCond{flp, truthValue(nodep->condp()), orZeros(maskap, flp, width),
                          orZeros(maskbp, flp, width)};
        return new AstCond{flp, truthUnknown(nodep->condp(), maskcp), unknownp, knownp};
    }
    // Largest value an index can have (capped)
    static uint64_t maxIndex(const AstNodeExpr* exprp) {
        constexpr uint64_t CAP = 1ULL << 30;
        if (const AstConst* const constp = VN_CAST(exprp, Const)) {
            if (constp->num().isAnyXZ() || constp->num().mostSetBitP1() > 30) return CAP;
            return constp->num().toUInt();
        }
        if (exprp->width() >= 30) return CAP;
        return (1ULL << exprp->width()) - 1;
    }
    // 1 bit: index <= last
    static AstNodeExpr* indexAtMost(FileLine* flp, AstNodeExpr* indexp, uint32_t last) {
        const int width = std::max(indexp->width(), 32);
        return new AstGte{flp, new AstConst{flp, AstConst::WidthedValue{}, width, last},
                          fitWidth(valueOf(indexp), width)};
    }
    AstNodeExpr* maskSel(FileLine* flp, AstSel* nodep) {
        const int width = nodep->widthConst();
        const int fromWidth = nodep->fromp()->width();
        AstNodeExpr* const maskfromp = maskOf(nodep->fromp());
        AstNodeExpr* const masklsbp = maskOf(nodep->lsbp());
        const AstNodeDType* const fromDtp = nodep->fromp()->dtypep()->skipRefp();
        const bool fourState = maskfromp || (fromDtp && fromDtp->isFourstate());
        AstNodeExpr* resultp = nullptr;
        if (!fourState || maxIndex(nodep->lsbp()) + width <= static_cast<uint64_t>(fromWidth)) {
            if (maskfromp) resultp = new AstSel{flp, maskfromp, valueOf(nodep->lsbp()), width};
        } else {
            // Bits past the end read X (IEEE 1800 11.5.1): select from {ones, mask}, and
            // all X when the select starts past the end.  The index is widened: V3Width
            // sized it for the operand, and V3Unknown's bounds check takes the
            // last bit of {ones, mask} at the index's width.
            AstNodeExpr* const extp = new AstConcat{flp, newConst(flp, width, true),
                                                    orZeros(maskfromp, flp, fromWidth)};
            AstNodeExpr* const lsbp
                = fitWidth(valueOf(nodep->lsbp()), std::max(nodep->lsbp()->width(), 32));
            AstNodeExpr* const selp = new AstSel{flp, extp, lsbp, width};
            resultp = new AstCond{flp, indexAtMost(flp, nodep->lsbp(), fromWidth - 1), selp,
                                  newConst(flp, width, true)};
        }
        // An unknown index makes every bit unknown
        if (masklsbp) resultp = orNull(resultp, spread(anyX(masklsbp), width));
        return resultp;
    }
    AstNodeExpr* maskArraySel(FileLine* flp, AstArraySel* nodep) {
        const int width = nodep->width();
        // Arrays have no masks; an unknown index reads X
        AstNodeExpr* resultp = nullptr;
        if (AstNodeExpr* const maskp = maskOf(nodep->bitp())) resultp = spread(anyX(maskp), width);
        // So does an index past the end, for four-state elements
        const AstNodeArrayDType* const adtypep
            = VN_CAST(nodep->fromp()->dtypep()->skipRefp(), NodeArrayDType);
        if (!adtypep || !nodep->dtypep()->skipRefp()->isFourstate()) return resultp;
        const int elements = adtypep->elementsConst();
        if (elements < 1 || maxIndex(nodep->bitp()) < static_cast<uint64_t>(elements)) {
            return resultp;
        }
        AstNodeExpr* const pastp
            = new AstCond{flp, indexAtMost(flp, nodep->bitp(), elements - 1),
                          newConst(flp, width, false), newConst(flp, width, true)};
        return orNull(resultp, pastp);
    }
    AstNodeExpr* maskShift(FileLine* flp, AstNodeBiop* nodep) {
        const int width = nodep->width();
        AstNodeExpr* const maskap = maskOf(nodep->lhsp());
        AstNodeExpr* const maskamtp = maskOf(nodep->rhsp());
        AstNodeExpr* resultp = nullptr;
        if (maskap) {
            AstNodeExpr* const amtp = valueOf(nodep->rhsp());
            if (VN_IS(nodep, ShiftL)) {
                resultp = new AstShiftL{flp, maskap, amtp, width};
            } else if (VN_IS(nodep, ShiftR)) {
                resultp = new AstShiftR{flp, maskap, amtp, width};
            } else {  // The sign bit's mask fills
                resultp = new AstShiftRS{flp, maskap, amtp, width};
            }
        }
        // An unknown amount makes every bit unknown
        if (maskamtp) resultp = orNull(resultp, spread(anyX(maskamtp), width));
        return resultp;
    }
    AstNodeExpr* maskDiv(FileLine* flp, AstNodeBiop* nodep) {
        AstNodeExpr* anyp = nullptr;
        if (AstNodeExpr* const maskp = maskOf(nodep->lhsp())) anyp = anyX(maskp);
        if (AstNodeExpr* const maskp = maskOf(nodep->rhsp())) anyp = orNull(anyp, anyX(maskp));
        const AstConst* const constp = VN_CAST(nodep->rhsp(), Const);
        if (!constp || constp->num().isEqZero()) {
            // Division by zero is X
            AstNodeExpr* const zerop
                = new AstEq{flp, valueOf(nodep->rhsp()),
                            newConst(flp, nodep->rhsp()->width(), false)};
            anyp = orNull(anyp, zerop);
        }
        return anyp ? spread(anyp, nodep->width()) : nullptr;
    }
    // Any other operator: all unknown when an operand has an unknown bit
    AstNodeExpr* maskOther(AstNodeExpr* nodep) {
        AstNodeExpr* anyp = nullptr;
        for (AstNode* const opp : {nodep->op1p(), nodep->op2p(), nodep->op3p(), nodep->op4p()}) {
            for (AstNode* np = opp; np; np = np->nextp()) {
                AstNode* operandp = np;
                if (const AstArg* const argp = VN_CAST(np, Arg)) operandp = argp->exprp();
                AstNodeExpr* const exprp = VN_CAST(operandp, NodeExpr);
                if (!exprp) continue;
                if (AstNodeExpr* const maskp = maskOf(exprp)) anyp = orNull(anyp, anyX(maskp));
            }
        }
        return anyp ? spread(anyp, nodep->width()) : nullptr;
    }
    AstNodeExpr* maskOfOp(AstNodeExpr* nodep) {
        FileLine* const flp = quietFl(nodep->fileline());
        const int width = nodep->width();
        if (const AstConst* const constp = VN_CAST(nodep, Const)) {
            if (!constp->num().isAnyXZ() || m_wild == Wild::XZ) return nullptr;
            V3Number num{nodep, width};
            num.opBitsXZ(constp->num());
            if (m_wild == Wild::Z) {  // Only the X bits
                V3Number zbits{nodep, width};
                zbits.opBitsZ(constp->num());
                V3Number notz{nodep, width};
                notz.opNot(zbits);
                V3Number xbits{nodep, width};
                xbits.opAnd(num, notz);
                if (xbits.isEqZero()) return nullptr;
                return new AstConst{flp, xbits};
            }
            return new AstConst{flp, num};
        }
        if (const AstNodeVarRef* const refp = VN_CAST(nodep, NodeVarRef)) {
            if (!refp->access().isReadOrRW()) return nullptr;
            return maskRef(refp, VAccess::READ);
        }
        // These are two-state; the value pass rewrites them
        if (VN_IS(nodep, EqCase) || VN_IS(nodep, NeqCase) || VN_IS(nodep, IsUnknown)) {
            return nullptr;
        }
        // Unknown bits are not counted (IEEE 1800 20.9), and their value bits are 0
        if (VN_IS(nodep, CountOnes) || VN_IS(nodep, OneHot) || VN_IS(nodep, OneHot0)) {
            return nullptr;
        }
        if (AstSel* const selp = VN_CAST(nodep, Sel)) return maskSel(flp, selp);
        if (AstArraySel* const aselp = VN_CAST(nodep, ArraySel)) return maskArraySel(flp, aselp);
        if (AstConcat* const catp = VN_CAST(nodep, Concat)) {
            AstNodeExpr* const maskap = maskOf(catp->lhsp());
            AstNodeExpr* const maskbp = maskOf(catp->rhsp());
            if (!maskap && !maskbp) return nullptr;
            return new AstConcat{flp, orZeros(maskap, flp, catp->lhsp()->width()),
                                 orZeros(maskbp, flp, catp->rhsp()->width())};
        }
        if (AstReplicate* const repp = VN_CAST(nodep, Replicate)) {
            if (!VN_IS(repp->countp(), Const)) return maskOther(nodep);
            AstNodeExpr* const maskp = maskOf(repp->srcp());
            if (!maskp) return nullptr;
            return new AstReplicate{flp, maskp, repp->countp()->cloneTree(false)};
        }
        if (AstExtend* const extp = VN_CAST(nodep, Extend)) {
            AstNodeExpr* const maskp = maskOf(extp->lhsp());
            return maskp ? new AstExtend{flp, maskp, width} : nullptr;
        }
        if (AstExtendS* const extp = VN_CAST(nodep, ExtendS)) {
            AstNodeExpr* const maskp = maskOf(extp->lhsp());
            return maskp ? new AstExtendS{flp, maskp, width} : nullptr;
        }
        if (VN_IS(nodep, Not) || VN_IS(nodep, Signed) || VN_IS(nodep, Unsigned)) {
            return maskOf(VN_AS(nodep, NodeUniop)->lhsp());
        }
        if (AstAnd* const andp = VN_CAST(nodep, And)) {
            return maskAndOr(flp, andp->lhsp(), maskOf(andp->lhsp()), andp->rhsp(),
                             maskOf(andp->rhsp()), false, false);
        }
        if (AstOr* const orp = VN_CAST(nodep, Or)) {
            return maskAndOr(flp, orp->lhsp(), maskOf(orp->lhsp()), orp->rhsp(),
                             maskOf(orp->rhsp()), true, false);
        }
        if (AstXor* const xorp = VN_CAST(nodep, Xor)) {
            return orNull(maskOf(xorp->lhsp()), maskOf(xorp->rhsp()));
        }
        if (AstRedOr* const redp = VN_CAST(nodep, RedOr)) return maskReduction(flp, redp, false);
        if (AstRedAnd* const redp = VN_CAST(nodep, RedAnd)) return maskReduction(flp, redp, true);
        if (AstRedXor* const redp = VN_CAST(nodep, RedXor)) {
            AstNodeExpr* const maskp = maskOf(redp->lhsp());
            return maskp ? anyX(maskp) : nullptr;
        }
        if (AstLogNot* const notp = VN_CAST(nodep, LogNot)) {
            AstNodeExpr* const maskp = maskOf(notp->lhsp());
            return maskp ? truthUnknown(notp->lhsp(), maskp) : nullptr;
        }
        if (AstLogAnd* const andp = VN_CAST(nodep, LogAnd)) return maskLogic(flp, andp, false);
        if (AstLogOr* const orp = VN_CAST(nodep, LogOr)) return maskLogic(flp, orp, true);
        if (VN_IS(nodep, Eq) || VN_IS(nodep, Neq)) {
            AstNodeBiop* const biopp = VN_AS(nodep, NodeBiop);
            return maskEq(flp, biopp->lhsp(), maskOf(biopp->lhsp()), biopp->rhsp(),
                          maskOf(biopp->rhsp()));
        }
        if (VN_IS(nodep, EqWild) || VN_IS(nodep, NeqWild)) {
            return maskEqWild(flp, VN_AS(nodep, NodeBiop));
        }
        if (AstCond* const condp = VN_CAST(nodep, Cond)) return maskCond(flp, condp);
        if (VN_IS(nodep, ShiftL) || VN_IS(nodep, ShiftR) || VN_IS(nodep, ShiftRS)) {
            return maskShift(flp, VN_AS(nodep, NodeBiop));
        }
        if (VN_IS(nodep, Div) || VN_IS(nodep, DivS) || VN_IS(nodep, ModDiv)
            || VN_IS(nodep, ModDivS)) {
            return maskDiv(flp, VN_AS(nodep, NodeBiop));
        }
        return maskOther(nodep);
    }
    // Unknown-bit mask of an expression (a new tree), or nullptr if it is always known
    AstNodeExpr* maskOf(AstNodeExpr* nodep) {
        if (!nodep || nodep->user3()) return nullptr;
        const AstNodeDType* const dtypep = nodep->dtypep();
        if (!dtypep) return nullptr;
        const AstNodeDType* const skipp = dtypep->skipRefp();
        if (!skipp || !skipp->isIntegralOrPacked() || nodep->width() < 1) return nullptr;
        // An operator made by an optimization may have the two-state type of a constant
        // operand, so its operands decide.  Other expressions of a two-state type (calls,
        // casts) are known.
        const bool isOperator
            = VN_IS(nodep, NodeUniop) || VN_IS(nodep, NodeBiop) || VN_IS(nodep, NodeTriop);
        if (!skipp->isFourstate() && !isOperator) return nullptr;
        AstNodeExpr* const maskp = maskOfOp(nodep);
        if (!maskp) return nullptr;
        return fitWidth(maskp, nodep->width());
    }

    // Mask target for an assignment target, or nullptr if the target has no mask.
    // Parts of a concatenation without a mask write a sink temporary.
    AstNodeExpr* maskLValue(AstNodeExpr* nodep) {
        if (const AstNodeVarRef* const refp = VN_CAST(nodep, NodeVarRef)) {
            return maskRef(refp, VAccess::WRITE);
        }
        if (const AstSel* const selp = VN_CAST(nodep, Sel)) {
            AstNodeExpr* const maskfromp = maskLValue(selp->fromp());
            if (!maskfromp) return nullptr;
            return new AstSel{quietFl(selp->fileline()), maskfromp, valueOf(selp->lsbp()),
                              selp->widthConst()};
        }
        if (const AstConcat* const catp = VN_CAST(nodep, Concat)) {
            AstNodeExpr* maskap = maskLValue(catp->lhsp());
            AstNodeExpr* maskbp = maskLValue(catp->rhsp());
            if (!maskap && !maskbp) return nullptr;
            FileLine* const flp = quietFl(catp->fileline());
            if (!maskap) maskap = sinkRef(flp, catp->lhsp()->width());
            if (!maskbp) maskbp = sinkRef(flp, catp->rhsp()->width());
            return new AstConcat{flp, maskap, maskbp};
        }
        return nullptr;
    }
    AstNodeExpr* sinkRef(FileLine* flp, int width) {
        AstVarRef* const refp = new AstVarRef{flp, newTempVar(flp, width), VAccess::WRITE};
        refp->user3(true);
        return refp;
    }
};

//######################################################################
// Masks for variables, ports and pins; mask logic for statements

class XPropVisitor final : public XPropBase {
    // METHODS - variables, ports, pins
    static bool needsMask(const AstVar* varp) {
        if (varp->user3()) return false;
        if (varp->isParam() || varp->isGenVar() || varp->isIfaceRef() || varp->isFuncLocal()
            || varp->isClassMember() || varp->isSc() || varp->isDpiOpenArray()
            || varp->isInoutOrRef()) {
            return false;
        }
        const AstNodeDType* const dtypep = varp->dtypep();
        if (!dtypep) return false;
        const AstNodeDType* const skipp = dtypep->skipRefp();
        return skipp && skipp->isIntegralOrPacked() && skipp->isFourstate() && varp->width() > 0;
    }
    void createMasks(AstNodeModule* modp) {
        const bool topModule = modp->user4() == MOD_TOP;
        std::vector<AstVar*> varps;
        modp->foreach([&](AstVar* varp) {
            if (needsMask(varp)) varps.push_back(varp);
        });
        for (AstVar* const varp : varps) {
            FileLine* const flp = quietFl(varp->fileline());
            const bool port = varp->isIO() && !topModule;
            VVarType type = VVarType::VAR;
            if (port) {
                type = varp->varType() == VVarType::WIRE ? VVarType::WIRE : VVarType::VAR;
            } else if (varp->isTemp()) {
                type = VVarType::MODULETEMP;
            }
            AstVar* const maskp
                = new AstVar{flp, type, varp->name() + "__Vxp", VFlagLogicPacked{}, varp->width()};
            if (port) maskp->direction(varp->direction());
            maskp->trace(varp->isTrace());
            maskp->lifetime(varp->lifetime());
            maskp->isContinuously(varp->isContinuously());
            maskp->user3(true);
            varp->user1p(maskp);
            varp->addNextHere(maskp);
            ++m_st.m_statMasks;
        }
    }
    void markDrivers(AstNodeModule* modp) {
        const auto markWritten = [](AstNode* nodep, int flag) {
            nodep->foreach([flag](AstNodeVarRef* refp) {
                AstVar* const varp = refp->varp();
                if (varp && refp->access().isWriteOrRW()) varp->user2(varp->user2() | flag);
            });
        };
        modp->foreach([&](AstAssignW* assp) { markWritten(assp->lhsp(), DRV_CONT); });
        modp->foreach([&](AstPin* pinp) {
            if (pinp->modVarp() && pinp->modVarp()->isWritable() && pinp->exprp()) {
                markWritten(pinp->exprp(), DRV_CONT);
            }
        });
        modp->foreach([&](AstInitialStatic* initp) { markWritten(initp, DRV_INIT); });
    }
    void addPins(AstNodeModule* modp) {
        VL_RESTORER(m_modp);
        VL_RESTORER(m_noTemps);
        m_modp = modp;
        m_noTemps = true;
        std::vector<AstPin*> pinps;
        modp->foreach([&](AstPin* pinp) {
            if (!pinp->user3()) pinps.push_back(pinp);
        });
        for (AstPin* const pinp : pinps) {
            AstVar* const portp = pinp->modVarp();
            if (!portp) continue;
            AstVar* const maskPortp = maskVarOf(portp);
            if (!maskPortp || !maskPortp->isIO()) continue;
            FileLine* const flp = quietFl(pinp->fileline());
            const int width = maskPortp->width();
            AstNodeExpr* const exprp = VN_CAST(pinp->exprp(), NodeExpr);
            AstNodeExpr* maskp;
            if (portp->isNonOutput()) {
                if (!exprp) {
                    maskp = newConst(flp, width, true);  // Unconnected input is Z
                } else {
                    maskp = orZeros(maskOf(exprp), flp, width);
                }
            } else {
                if (!exprp) continue;
                maskp = maskLValue(exprp);
                if (!maskp) continue;
            }
            AstPin* const newp = new AstPin{flp, pinp->pinNum(), maskPortp->name(), maskp};
            newp->modVarp(maskPortp);
            newp->user3(true);
            pinp->addNextHere(newp);
        }
    }
    // Variables start unknown unless continuously driven, initialized or inputs
    void addMaskInits(AstNodeModule* modp) {
        FileLine* const flp = quietFl(modp->fileline());
        AstNodeStmt* stmtsp = nullptr;
        modp->foreach([&](AstVar* varp) {
            AstVar* const maskp = maskVarOf(varp);
            if (!maskp) return;
            if (varp->user2() & (DRV_CONT | DRV_INIT)) return;
            if (varp->isIO() && varp->isNonOutput()) return;
            if (varp->lifetime().isAutomatic()) return;  // Written before it is read
            AstVarRef* const refp = new AstVarRef{flp, maskp, VAccess::WRITE};
            refp->user3(true);
            AstAssign* const assp = new AstAssign{flp, refp, newConst(flp, maskp->width(), true)};
            assp->user3(true);
            stmtsp = AstNode::addNextNull(stmtsp, assp);
        });
        if (!stmtsp) return;
        AstInitialStatic* const initp = new AstInitialStatic{flp, stmtsp};
        initp->user3(true);
        if (modp->stmtsp()) {
            modp->stmtsp()->addHereThisAsNext(initp);
        } else {
            modp->addStmtsp(initp);
        }
    }

    // METHODS - statements
    bool firstVisit(AstNodeStmt* nodep) {
        return !nodep->user3() && m_st.m_done.insert(nodep).second;
    }
    void insertAfter(AstNodeStmt* nodep, AstNodeStmt* newp) {
        AstAssignW* const assp = VN_CAST(newp, AssignW);
        if (assp && m_alwaysp && m_alwaysp->keyword() == VAlwaysKwd::CONT_ASSIGN) {
            AstAlways* const alwaysp = new AstAlways{assp};
            alwaysp->user3(true);
            m_alwaysp->addNextHere(alwaysp);
            return;
        }
        nodep->addNextHere(newp);
    }
    static AstNode* cloneTiming(const AstNodeAssign* nodep) {
        return nodep->timingControlp() ? nodep->timingControlp()->cloneTree(false) : nullptr;
    }
    // Set the masks of variables written as a side effect (output arguments) to known
    void clearWritten(AstNodeStmt* nodep, AstNode* exprp) {
        if (m_continuous) return;
        std::vector<AstNodeVarRef*> refps;
        exprp->foreach([&](AstNodeVarRef* refp) {
            if (refp->access().isWriteOrRW() && maskVarOf(refp->varp())) refps.push_back(refp);
        });
        FileLine* const flp = quietFl(nodep->fileline());
        for (AstNodeVarRef* const refp : refps) {
            AstNodeExpr* const maskp = maskRef(refp, VAccess::WRITE);
            AstAssign* const assp = new AstAssign{flp, maskp, newConst(flp, maskp->width(), false)};
            assp->user3(true);
            nodep->addNextHere(assp);
        }
    }
    void processAssign(AstNodeAssign* nodep) {
        AstNodeExpr* const lhsp = nodep->lhsp();
        const int width = lhsp->width();
        AstNodeExpr* maskrp = maskOf(nodep->rhsp());
        AstNodeExpr* const masklp = maskLValue(lhsp);
        clearWritten(nodep, nodep->rhsp());
        if (!maskrp && !masklp) return;
        ++m_st.m_statAssigns;
        FileLine* const flp = quietFl(nodep->fileline());
        if (maskrp && masklp && !m_continuous
            && (nodep->timingControlp() || !readsOnlyMade(maskrp))) {
            // Evaluate the mask before the assignment changes what it reads
            maskrp = toTemp(maskrp);
        }
        if (masklp) {
            AstNodeExpr* const valuep = maskrp ? fitWidth(maskrp->cloneTree(false), width)
                                               : newConst(flp, width, false);
            AstNodeAssign* massp;
            if (VN_IS(nodep, AssignW)) {
                massp = new AstAssignW{flp, masklp, valuep, cloneTiming(nodep)};
            } else if (VN_IS(nodep, AssignDly)) {
                massp = new AstAssignDly{flp, masklp, valuep, cloneTiming(nodep)};
            } else if (VN_IS(nodep, AssignForce)) {
                massp = new AstAssignForce{flp, masklp, valuep};
            } else {  // After any delay of the assignment itself
                massp = new AstAssign{flp, masklp, valuep};
            }
            massp->user3(true);
            insertAfter(nodep, massp);
        }
        if (maskrp) {
            // Unknown bits of the value are kept at 0
            AstNodeExpr* const rhsp = nodep->rhsp()->unlinkFrBack();
            AstNodeExpr* const keepp = new AstNot{flp, fitWidth(maskrp, rhsp->width())};
            nodep->rhsp(new AstAnd{flp, rhsp, keepp});
        }
    }
    // Assignments under statements, for setting their targets to X
    static void collectTargets(AstNode* stmtsp, std::vector<AstNodeAssign*>& targets) {
        for (AstNode* np = stmtsp; np; np = np->nextp()) {
            np->foreach([&](AstNodeAssign* assp) {
                if (assp->user3() || !(VN_IS(assp, Assign) || VN_IS(assp, AssignDly))) return;
                for (const AstNodeAssign* const otherp : targets) {
                    if (otherp->type() == assp->type() && otherp->lhsp()->sameTree(assp->lhsp())) {
                        return;
                    }
                }
                targets.push_back(assp);
            });
        }
    }
    AstNodeStmt* xAssigns(const std::vector<AstNodeAssign*>& targets) {
        AstNodeStmt* stmtsp = nullptr;
        for (AstNodeAssign* const assp : targets) {
            AstNodeExpr* const masklp = maskLValue(assp->lhsp());
            if (!masklp) continue;
            FileLine* const flp = quietFl(assp->fileline());
            const int width = assp->lhsp()->width();
            AstNodeExpr* const lhsp = assp->lhsp()->cloneTree(false);
            AstNodeExpr* const zerop = newConst(flp, width, false);
            AstNodeExpr* const onesp = newConst(flp, masklp->width(), true);
            AstNodeAssign* valuep;
            AstNodeAssign* maskp;
            if (VN_IS(assp, AssignDly)) {
                valuep = new AstAssignDly{flp, lhsp, zerop};
                maskp = new AstAssignDly{flp, masklp, onesp};
            } else {
                valuep = new AstAssign{flp, lhsp, zerop};
                maskp = new AstAssign{flp, masklp, onesp};
            }
            valuep->user3(true);
            maskp->user3(true);
            stmtsp = AstNode::addNextNull(stmtsp, valuep);
            stmtsp = AstNode::addNextNull(stmtsp, maskp);
        }
        return stmtsp;
    }
    // Pessimistic: IF(unknown) {xsp, each target = X} ELSE nodep
    void guardUnknown(AstNodeStmt* nodep, AstNodeExpr* unknownp, AstNodeStmt* xsp) {
        AstIf* const ifp = new AstIf{quietFl(nodep->fileline()), unknownp, xsp};
        ifp->user3(true);
        nodep->replaceWith(ifp);
        ifp->addElsesp(nodep);
    }
    void iterateCaseItems(AstCase* nodep) {
        for (AstCaseItem* itemp = nodep->itemsp(); itemp;
             itemp = VN_AS(itemp->nextp(), CaseItem)) {
            iterateAndNextNull(itemp->stmtsp());
        }
    }
    // Item constant for a widened case: {mask half, value half}
    static AstConst* widenConst(FileLine* flp, const AstConst* constp, int width,
                                const AstCase* casep) {
        const V3Number& in = constp->num();
        V3Number out{flp, 2 * width, 0};
        for (int bit = 0; bit < width; ++bit) {
            const bool inRange = bit < in.width();
            const bool isX = inRange && in.bitIsX(bit);
            const bool isZ = inRange && in.bitIsZ(bit);
            const bool isOne = inRange && in.bitIs1(bit);
            char hi;
            char lo;
            if (casep->casex()) {  // Halves are "could be 1", "could be 0"; X, Z, ? match all
                hi = (isX || isZ) ? 'z' : isOne ? '1' : 'z';
                lo = (isX || isZ) ? 'z' : isOne ? 'z' : '1';
            } else if (casep->casez()) {  // Z and ? match all; X matches unknown
                hi = isZ ? 'z' : isX ? '1' : '0';
                lo = isZ ? 'z' : isOne ? '1' : '0';
            } else {  // X matches unknown.  Z (and ?) matches nothing: an unknown is X, and
                // no selector bit is 1 in both halves
                hi = (isX || isZ) ? '1' : '0';
                lo = (isZ || isOne) ? '1' : '0';
            }
            out.setBit(bit, lo);
            out.setBit(bit + width, hi);
        }
        return new AstConst{flp, out};
    }
    void replaceExpr(AstNodeExpr* oldp, AstNodeExpr* newp) {
        oldp->replaceWith(newp);
        VL_DO_DANGLING(pushDeletep(oldp), oldp);
    }
    // Optimistic: selector and items become {mask, value & ~mask}, matching as ===
    void widenCase(AstCase* nodep) {
        AstNodeExpr* const selp = nodep->exprp();
        const int width = selp->width();
        // Items with statements in them are evaluated in order, so they are not copied
        const auto hasStmts = [](const AstNode* np) {
            return np->exists([](const AstExprStmt*) { return true; });
        };
        bool stmts = hasStmts(selp);
        for (AstCaseItem* itemp = nodep->itemsp(); itemp && !stmts;
             itemp = VN_AS(itemp->nextp(), CaseItem)) {
            for (AstNode* condp = itemp->condsp(); condp && !stmts; condp = condp->nextp()) {
                stmts = hasStmts(condp);
            }
        }
        if (stmts) {
            iterateCaseItems(nodep);
            return;
        }
        AstNodeExpr* masksp = maskOf(selp);
        std::vector<AstNodeExpr*> itemMasks;  // Masks of the non-constant items, in order
        bool anyItemMask = false;
        bool nonConst = false;
        // A wildcard inside an item that is not a constant: casex X or Z, casez Z.
        // Only V3Case matches wildcards, and only those of constant items.
        bool wildInItem = false;
        // Widened constant items overlap where the items overlap, unless an item has
        // an X (plain case: or Z), which V3Case leaves out of its two-state checks, or
        // the case is casex, where an unknown selector bit matches every item
        bool keepFl = !nodep->casex();
        for (AstCaseItem* itemp = nodep->itemsp(); itemp;
             itemp = VN_AS(itemp->nextp(), CaseItem)) {
            for (AstNodeExpr* condp = itemp->condsp(); condp;
                 condp = VN_AS(condp->nextp(), NodeExpr)) {
                if (const AstConst* const constp = VN_CAST(condp, Const)) {
                    if (nodep->casez() ? constp->num().isAnyX() : constp->num().isAnyXZ()) {
                        keepFl = false;
                    }
                    continue;
                }
                nonConst = true;
                if (nodep->casex()
                    || (nodep->casez() && condp->exists([](const AstConst* cp) {
                           return cp->num().isAnyZ();
                       }))) {
                    wildInItem = true;
                }
                AstNodeExpr* const maskp = maskOf(condp);
                if (maskp) anyItemMask = true;
                itemMasks.push_back(maskp);
            }
        }
        if ((!masksp && !anyItemMask) || wildInItem) {
            if (masksp) VL_DO_DANGLING(pushDeletep(masksp), masksp);
            for (AstNodeExpr* const maskp : itemMasks) {
                if (maskp) pushDeletep(maskp);
            }
            iterateCaseItems(nodep);
            return;
        }
        ++m_st.m_statCases;
        FileLine* const flp = quietFl(nodep->fileline());
        masksp = share(masksp);
        AstNodeExpr* hip;
        AstNodeExpr* lop;
        if (nodep->casex()) {  // {could be 1, could be 0}
            hip = new AstOr{flp, valueOf(selp),
                            orZeros(masksp ? masksp->cloneTree(false) : nullptr, flp, width)};
            lop = new AstOr{flp, new AstNot{flp, valueOf(selp)}, orZeros(masksp, flp, width)};
        } else {
            hip = orZeros(masksp ? masksp->cloneTree(false) : nullptr, flp, width);
            lop = masksp ? new AstAnd{flp, valueOf(selp), new AstNot{flp, masksp}}
                         : valueOf(selp);
        }
        replaceExpr(selp, new AstConcat{flp, hip, lop});
        size_t maskIdx = 0;
        for (AstCaseItem* itemp = nodep->itemsp(); itemp;
             itemp = VN_AS(itemp->nextp(), CaseItem)) {
            for (AstNodeExpr* condp = itemp->condsp(); condp;) {
                AstNodeExpr* const nextp = VN_AS(condp->nextp(), NodeExpr);
                AstNodeExpr* newp;
                if (const AstConst* const constp = VN_CAST(condp, Const)) {
                    // The item's own location, so overlapping items are still reported
                    newp = widenConst(keepFl ? constp->fileline() : flp, constp, width, nodep);
                } else {
                    AstNodeExpr* const maskp = share(itemMasks.at(maskIdx++));
                    AstNodeExpr* const ihip
                        = orZeros(maskp ? maskp->cloneTree(false) : nullptr, flp, width);
                    AstNodeExpr* const ilop
                        = maskp ? new AstAnd{flp, fitWidth(valueOf(condp), width),
                                             new AstNot{flp, fitWidth(maskp, width)}}
                                : fitWidth(valueOf(condp), width);
                    // Computed before the case: V3Unknown keeps X constants inside case
                    // items for V3Case, which handles them only at the top of an item
                    newp = toTemp(new AstConcat{flp, ihip, ilop});
                }
                replaceExpr(condp, newp);
                condp = nextp;
            }
        }
        // Case values with an unknown bit are not covered; this is no latch
        nodep->fileline(flp);
        if (m_alwaysp) {
            FileLine* const alwaysFlp = new FileLine{m_alwaysp->fileline()};
            alwaysFlp->warnOff(V3ErrorCode::LATCH, true);
            m_alwaysp->fileline(alwaysFlp);
        }
        iterateCaseItems(nodep);
    }
    // Pessimistic: an unknown selector or item sets each target to X.  With no target
    // that has a mask, the case matches as when optimistic.
    void guardCase(AstCase* nodep) {
        std::vector<AstNodeAssign*> targets;
        for (AstCaseItem* itemp = nodep->itemsp(); itemp;
             itemp = VN_AS(itemp->nextp(), CaseItem)) {
            collectTargets(itemp->stmtsp(), targets);
        }
        AstNodeStmt* xsp = xAssigns(targets);
        if (!xsp) {
            widenCase(nodep);
            return;
        }
        AstNodeExpr* unknownp = nullptr;
        if (AstNodeExpr* const maskp = maskOf(nodep->exprp())) unknownp = anyX(maskp);
        {
            // A wildcard of a constant inside an item matches anything, so is known
            VL_RESTORER(m_wild);
            m_wild = nodep->casex() ? Wild::XZ : nodep->casez() ? Wild::Z : Wild::NONE;
            for (AstCaseItem* itemp = nodep->itemsp(); itemp;
                 itemp = VN_AS(itemp->nextp(), CaseItem)) {
                for (AstNodeExpr* condp = itemp->condsp(); condp;
                     condp = VN_AS(condp->nextp(), NodeExpr)) {
                    if (VN_IS(condp, Const)) continue;
                    if (AstNodeExpr* const maskp = maskOf(condp)) {
                        unknownp = orNull(unknownp, anyX(maskp));
                    }
                }
            }
        }
        iterateCaseItems(nodep);
        if (!unknownp) {
            VL_DO_DANGLING(pushDeletep(xsp), xsp);
            return;
        }
        ++m_st.m_statCases;
        guardUnknown(nodep, unknownp, xsp);
    }

    // VISITORS
    void visit(AstNetlist* nodep) override {
        // The wrapper instantiates the top modules
        for (AstNodeModule* modp = nodep->modulesp(); modp;
             modp = VN_AS(modp->nextp(), NodeModule)) {
            if (!modp->isTop()) continue;
            modp->user4(MOD_SKIP);
            modp->foreach([](AstCell* cellp) {
                if (cellp->modp() && !cellp->modp()->user4()) cellp->modp()->user4(MOD_TOP);
            });
        }
        std::vector<AstNodeModule*> modps;
        for (AstNodeModule* modp = nodep->modulesp(); modp;
             modp = VN_AS(modp->nextp(), NodeModule)) {
            if (!modp->user4()) {
                const bool normal = (VN_IS(modp, Module) || VN_IS(modp, Package))
                                    && !modp->isConstPool();
                modp->user4(normal ? MOD_NORMAL : MOD_SKIP);
            }
            if (isModuleKind(modp)) modps.push_back(modp);
        }
        for (AstNodeModule* const modp : modps) createMasks(modp);
        for (AstNodeModule* const modp : modps) markDrivers(modp);
        for (AstNodeModule* const modp : modps) addPins(modp);
        for (AstNodeModule* const modp : modps) addMaskInits(modp);
        for (AstNodeModule* const modp : modps) iterate(modp);
    }
    void visit(AstNodeModule* nodep) override {
        if (!isModuleKind(nodep)) return;  // Also classes inside packages
        VL_RESTORER(m_modp);
        m_modp = nodep;
        iterateChildren(nodep);
    }
    void visit(AstNodeFTask* nodep) override {
        VL_RESTORER(m_ftaskp);
        VL_RESTORER(m_alwaysp);
        m_ftaskp = nodep;
        m_alwaysp = nullptr;
        iterateChildren(nodep);
    }
    void visit(AstNodeProcedure* nodep) override {
        if (nodep->user3()) return;
        VL_RESTORER(m_alwaysp);
        m_alwaysp = VN_CAST(nodep, Always);
        iterateChildren(nodep);
    }
    void visit(AstNodeAssign* nodep) override {
        if (!firstVisit(nodep)) return;
        if (!VN_IS(nodep, Assign) && !VN_IS(nodep, AssignDly) && !VN_IS(nodep, AssignW)
            && !VN_IS(nodep, AssignForce)) {
            return;
        }
        VL_RESTORER(m_stmtp);
        VL_RESTORER(m_continuous);
        VL_RESTORER(m_noTemps);
        m_stmtp = nodep;
        if (VN_IS(nodep, AssignW)) m_continuous = true;
        if (VN_IS(nodep, AssignForce)) m_noTemps = true;
        processAssign(nodep);
    }
    void visit(AstIf* nodep) override {
        if (!firstVisit(nodep)) return;
        VL_RESTORER(m_stmtp);
        m_stmtp = nodep;
        AstNodeExpr* maskp = maskOf(nodep->condp());
        if (!maskp) {
            iterateAndNextNull(nodep->thensp());
            iterateAndNextNull(nodep->elsesp());
            return;
        }
        ++m_st.m_statConds;
        FileLine* const flp = quietFl(nodep->fileline());
        maskp = truthUnknown(nodep->condp(), maskp);
        // Pessimistic: IF(unknown) {each target = X} ELSE nodep
        AstNodeStmt* xsp = nullptr;
        if (pessimistic()) {
            std::vector<AstNodeAssign*> targets;
            collectTargets(nodep->thensp(), targets);
            collectTargets(nodep->elsesp(), targets);
            xsp = xAssigns(targets);
        }
        if (!xsp) {
            // Optimistic, or no target has a mask: an unknown condition takes the else
            // branch
            AstNodeExpr* const condp = nodep->condp()->unlinkFrBack();
            nodep->condp(new AstLogAnd{flp, condp, new AstLogNot{flp, maskp}});
        }
        iterateAndNextNull(nodep->thensp());
        iterateAndNextNull(nodep->elsesp());
        if (xsp) guardUnknown(nodep, maskp, xsp);
    }
    void visit(AstCase* nodep) override {
        if (!firstVisit(nodep)) return;
        VL_RESTORER(m_stmtp);
        m_stmtp = nodep;
        if (nodep->caseInside() || nodep->caseMatches()) {
            iterateCaseItems(nodep);
        } else if (pessimistic()) {
            guardCase(nodep);
        } else {
            widenCase(nodep);
        }
    }
    void visit(AstLoopTest* nodep) override {
        if (!firstVisit(nodep)) return;
        VL_RESTORER(m_stmtp);
        m_stmtp = nodep;
        AstNodeExpr* maskp = maskOf(nodep->condp());
        if (!maskp) return;
        ++m_st.m_statConds;
        FileLine* const flp = quietFl(nodep->fileline());
        maskp = truthUnknown(nodep->condp(), maskp);
        AstNodeExpr* const condp = nodep->condp()->unlinkFrBack();
        nodep->condp(new AstLogAnd{flp, condp, new AstLogNot{flp, maskp}});
    }
    void visit(AstStmtExpr* nodep) override {
        if (!firstVisit(nodep)) return;
        clearWritten(nodep, nodep->exprp());
    }
    void visit(AstSenItem* nodep) override {
        if (nodep->user3() || nodep->edgeType() != VEdgeType::ET_CHANGED || !nodep->sensp()) {
            return;
        }
        VL_RESTORER(m_noTemps);
        m_noTemps = true;
        AstNodeExpr* const maskp = maskOf(nodep->sensp());
        if (!maskp) return;
        AstSenItem* const newp
            = new AstSenItem{quietFl(nodep->fileline()), VEdgeType::ET_CHANGED, maskp};
        newp->user3(true);
        nodep->addNextHere(newp);
    }
    void visit(AstNodeStmt* nodep) override {
        if (!firstVisit(nodep)) return;
        VL_RESTORER(m_stmtp);
        m_stmtp = nodep;
        iterateChildren(nodep);
    }
    void visit(AstCell*) override {}  // Pins done
    void visit(AstVar*) override {}
    void visit(AstNodeExpr*) override {}  // Statements own their expressions
    void visit(AstNode* nodep) override { iterateChildren(nodep); }

public:
    // CONSTRUCTORS
    XPropVisitor(AstNetlist* nodep, XPropState& st)
        : XPropBase{st} {
        iterate(nodep);
    }
    ~XPropVisitor() override = default;
};

//######################################################################
// $isunknown, === and !== read the masks

class XPropValueVisitor final : public XPropBase {
    void caseCompare(AstNodeBiop* nodep, bool neq) {
        AstNodeExpr* const lhsp = nodep->lhsp();
        AstNodeExpr* const rhsp = nodep->rhsp();
        AstNodeExpr* maskap = maskOf(lhsp);
        AstNodeExpr* maskbp = maskOf(rhsp);
        if (!maskap && !maskbp) return;  // Two-state compare
        ++m_st.m_statValues;
        FileLine* const flp = quietFl(nodep->fileline());
        const int width = std::max(lhsp->width(), rhsp->width());
        maskap = share(maskap);
        maskbp = share(maskbp);
        const auto knownp = [&](AstNodeExpr* exprp, AstNodeExpr* maskp) -> AstNodeExpr* {
            AstNodeExpr* const valuep = fitWidth(valueOf(exprp), width);
            if (!maskp) return valuep;
            return new AstAnd{flp, valuep,
                              new AstNot{flp, fitWidth(maskp->cloneTree(false), width)}};
        };
        AstNodeExpr* const valueap = knownp(lhsp, maskap);
        AstNodeExpr* const valuebp = knownp(rhsp, maskbp);
        AstNodeExpr* const masksap = orZeros(maskap, flp, width);
        AstNodeExpr* const masksbp = orZeros(maskbp, flp, width);
        AstNodeExpr* newp;
        if (neq) {
            newp = new AstLogOr{flp, new AstNeq{flp, valueap, valuebp},
                                new AstNeq{flp, masksap, masksbp}};
        } else {
            newp = new AstLogAnd{flp, new AstEq{flp, valueap, valuebp},
                                 new AstEq{flp, masksap, masksbp}};
        }
        nodep->replaceWith(newp);
        VL_DO_DANGLING(pushDeletep(nodep), nodep);
    }

    // VISITORS
    void visit(AstNodeModule* nodep) override {
        if (!isModuleKind(nodep)) return;
        VL_RESTORER(m_modp);
        m_modp = nodep;
        iterateChildren(nodep);
    }
    void visit(AstNodeFTask* nodep) override {
        VL_RESTORER(m_ftaskp);
        VL_RESTORER(m_alwaysp);
        m_ftaskp = nodep;
        m_alwaysp = nullptr;
        iterateChildren(nodep);
    }
    void visit(AstNodeProcedure* nodep) override {
        VL_RESTORER(m_alwaysp);
        m_alwaysp = VN_CAST(nodep, Always);
        iterateChildren(nodep);
    }
    void visit(AstNodeStmt* nodep) override {
        VL_RESTORER(m_stmtp);
        VL_RESTORER(m_continuous);
        VL_RESTORER(m_noTemps);
        m_stmtp = nodep;
        if (VN_IS(nodep, AssignW)) m_continuous = true;
        if (VN_IS(nodep, AssignForce) || VN_IS(nodep, Wait)) m_noTemps = true;
        iterateChildren(nodep);
    }
    void visit(AstSenTree* nodep) override {
        VL_RESTORER(m_noTemps);
        m_noTemps = true;
        iterateChildren(nodep);
    }
    void visit(AstCell* nodep) override {
        VL_RESTORER(m_noTemps);
        m_noTemps = true;
        iterateChildren(nodep);
    }
    void visit(AstVar*) override {}
    void visit(AstIsUnknown* nodep) override {
        iterateChildren(nodep);
        ++m_st.m_statValues;
        AstNodeExpr* const maskp = maskOf(nodep->lhsp());
        AstNodeExpr* const newp = maskp ? anyX(maskp)
                                        : new AstConst{quietFl(nodep->fileline()),
                                                       AstConst::BitFalse{}};
        nodep->replaceWith(newp);
        VL_DO_DANGLING(pushDeletep(nodep), nodep);
    }
    void visit(AstEqCase* nodep) override {
        iterateChildren(nodep);
        caseCompare(nodep, false);
    }
    void visit(AstNeqCase* nodep) override {
        iterateChildren(nodep);
        caseCompare(nodep, true);
    }
    void visit(AstNode* nodep) override { iterateChildren(nodep); }

public:
    // CONSTRUCTORS
    XPropValueVisitor(AstNetlist* nodep, XPropState& st)
        : XPropBase{st} {
        iterate(nodep);
    }
    ~XPropValueVisitor() override = default;
};

//######################################################################
// XProp class functions

bool V3XProp::mode(const std::string& name) {
    if (name == "optimistic") {
        s_mode = XPropMode::OPTIMISTIC;
    } else if (name == "pessimistic") {
        s_mode = XPropMode::PESSIMISTIC;
    } else if (name == "off") {
        s_mode = XPropMode::OFF;
    } else {
        return false;
    }
    return true;
}

bool V3XProp::enabled() { return s_mode != XPropMode::OFF; }

bool V3XProp::pending() { return enabled() && !s_done; }

void V3XProp::xpropAll(AstNetlist* nodep) {
    UINFO(2, __FUNCTION__ << ":");
    {
        XPropState state;
        { XPropVisitor{nodep, state}; }
        { XPropValueVisitor{nodep, state}; }
    }  // Destruct before checking
    s_done = true;
    V3Global::dumpCheckGlobalTree("xprop", 0, dumpTreeEitherLevel() >= 3);
}
