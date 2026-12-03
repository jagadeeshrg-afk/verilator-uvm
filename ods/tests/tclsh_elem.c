/* tclsh for the GTKWave session tests (test_gtkwave_session.py), with one
 * extra command:
 *
 *   setvar_elem NAME VALUE
 *
 * sets a variable the way the stock GTKWave sets its callback variables
 * (gtkwave::cbTreeSigDoubleClick ...): Tcl_SetVar with TCL_LIST_ELEMENT |
 * TCL_GLOBAL_ONLY, result ignored.  Tcl 8.6.17 leaves the variable undefined
 * when such a set lands on a variable that has a value, so the session must
 * clear the variable after each read (ods::cbval); the test checks that it
 * does.  Built by the test against the system's libtcl8.6:
 *
 *   gcc -I/usr/include/tcl8.6 -o tclsh_elem tclsh_elem.c -ltcl8.6
 */
#include <tcl.h>

static int setvar_elem(ClientData cd, Tcl_Interp *interp, int objc,
                       Tcl_Obj *const objv[])
{
    (void)cd;
    if (objc != 3) {
        Tcl_WrongNumArgs(interp, 1, objv, "name value");
        return TCL_ERROR;
    }
    Tcl_SetVar(interp, Tcl_GetString(objv[1]), Tcl_GetString(objv[2]),
               TCL_LIST_ELEMENT | TCL_GLOBAL_ONLY);
    Tcl_ResetResult(interp);
    return TCL_OK;
}

static int app_init(Tcl_Interp *interp)
{
    if (Tcl_Init(interp) != TCL_OK) {
        return TCL_ERROR;
    }
    Tcl_CreateObjCommand(interp, "setvar_elem", setvar_elem, NULL, NULL);
    return TCL_OK;
}

int main(int argc, char **argv)
{
    Tcl_Main(argc, argv, app_init);
    return 0;
}
