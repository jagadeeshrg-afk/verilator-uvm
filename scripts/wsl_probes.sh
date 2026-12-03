#!/bin/bash
# Probe which SystemVerilog assertion / coverage / misc constructs the new Verilator accepts.
# Each probe is one small legal-SystemVerilog file; it is linted only (seconds each).
. "$HOME/vl-deps/env.sh"
export VERILATOR_ROOT="$HOME/verilator"
P="$HOME/vl-work/probes"
rm -rf "$P"; mkdir -p "$P"; cd "$P" || exit 1

# probe <name> <description> : property body comes on stdin and is wrapped in a standard module
sva() {
  name="$1"; desc="$2"
  {
    echo "module t(input logic clk, clk2, rst_n, a, b, c, input logic [7:0] d, q);"
    echo "  default clocking cb @(posedge clk); endclocking"
    echo "  default disable iff (!rst_n);"
    cat
    echo "endmodule"
  } > "$name.sv"
  echo "$desc" > "$name.desc"
}
raw() { name="$1"; desc="$2"; cat > "$name.sv"; echo "$desc" > "$name.desc"; }

sva a01 'ranged delay in consequent: a |-> ##[1:3] b'            <<'EOF'
  assert property (a |-> ##[1:3] b);
EOF
sva a02 'ranged delay in antecedent: a ##[1:3] b |-> c'          <<'EOF'
  assert property (a ##[1:3] b |-> c);
EOF
sva a03 'consecutive repetition: b[*3]'                           <<'EOF'
  assert property (a |-> b[*3]);
EOF
sva a04 'ranged repetition: b[*1:3] ##1 c'                        <<'EOF'
  assert property (a |-> b[*1:3] ##1 c);
EOF
sva a05 'goto repetition: b[->2] ##1 c'                           <<'EOF'
  assert property (a |-> b[->2] ##1 c);
EOF
sva a06 'nonconsecutive repetition: b[=2] ##1 c'                  <<'EOF'
  assert property (a |-> b[=2] ##1 c);
EOF
sva a07 'nonconsecutive range: b[=1:2] ##1 c'                     <<'EOF'
  assert property (a |-> b[=1:2] ##1 c);
EOF
sva a08 's_eventually'                                            <<'EOF'
  assert property (a |-> s_eventually b);
EOF
sva a09 'nexttime'                                                <<'EOF'
  assert property (a |-> nexttime b);
EOF
sva a10 's_nexttime'                                              <<'EOF'
  assert property (a |-> s_nexttime b);
EOF
sva a11 'nexttime [2]'                                            <<'EOF'
  assert property (a |-> nexttime [2] b);
EOF
sva a12 'eventually [1:3]'                                        <<'EOF'
  assert property (a |-> eventually [1:3] b);
EOF
sva a13 's_eventually [1:3]'                                      <<'EOF'
  assert property (a |-> s_eventually [1:3] b);
EOF
sva a14 'first_match'                                             <<'EOF'
  assert property (a |-> first_match(b ##[1:3] c));
EOF
sva a15 'throughout'                                              <<'EOF'
  assert property (a |-> (b throughout (c ##2 c)));
EOF
sva a16 'within'                                                  <<'EOF'
  assert property (a |-> ((b ##1 b) within (c ##3 c)));
EOF
sva a17 'intersect with a ranged operand'                         <<'EOF'
  assert property (a |-> ((b ##[1:2] c) intersect (c ##2 c)));
EOF
sva a18 'local variable in a property'                            <<'EOF'
  property p;
    logic [7:0] x;
    (a, x = d) |-> ##2 (q == x);
  endproperty
  assert property (p);
EOF
sva a19 'multiclock property'                                     <<'EOF'
  assert property (@(posedge clk) a |=> @(posedge clk2) b);
EOF
sva a20 'expect statement'                                        <<'EOF'
  initial begin
    expect (@(posedge clk) a ##1 b) else $error("expect failed");
  end
EOF
sva a21 'until'                                                   <<'EOF'
  assert property (a |-> (b until c));
EOF
sva a22 's_until_with'                                            <<'EOF'
  assert property (a |-> (b s_until_with c));
EOF
sva a23 'property implies'                                        <<'EOF'
  assert property ((a |-> b) implies (c |-> a));
EOF
sva a24 'property not / or / and'                                 <<'EOF'
  assert property ((not (a ##1 b)) or (c and a));
EOF
sva a25 'property if / else'                                      <<'EOF'
  assert property (if (a) (b |=> c) else (c |=> b));
EOF
sva a26 'property case'                                           <<'EOF'
  assert property (case (d[1:0]) 2'd0: a |=> b; 2'd1: b |=> c; default: 1; endcase);
EOF
sva a27 'sequence .triggered'                                     <<'EOF'
  sequence s; a ##1 b; endsequence
  assert property (c |-> s.triggered);
EOF
sva a28 '$past with depth 2'                                      <<'EOF'
  assert property (a |-> q == $past(d, 2));
EOF
sva a29 'followed-by: a #-# b'                                    <<'EOF'
  assert property (a #-# b);
EOF
sva a30 'strong(sequence)'                                        <<'EOF'
  assert property (a |-> strong(b ##[1:3] c));
EOF
sva a31 'accept_on'                                               <<'EOF'
  assert property (accept_on(c) (a |=> b));
EOF
sva a32 'sequence used as event control: @(s)'                    <<'EOF'
  sequence s; @(posedge clk) a ##1 b; endsequence
  initial begin @(s); $display("matched"); end
EOF
sva a33 'cover sequence'                                          <<'EOF'
  cover sequence (a ##[1:3] b);
EOF
sva a34 'assertion inside a clocking block'                       <<'EOF'
  clocking cb2 @(posedge clk);
    property pc; a |=> b; endproperty
  endclocking
  assert property (cb2.pc);
EOF
sva a35 'deferred immediate assertion: assert final'              <<'EOF'
  always_comb assert final (!(a && b));
EOF
sva a36 'wait_order'                                              <<'EOF'
  event e1, e2;
  initial begin wait_order (e1, e2) $display("ok"); else $error("order"); end
EOF

raw b01 'bind to a module name'                                   <<'EOF'
module chk(input logic x); endmodule
module sub(input logic x); endmodule
module t; logic x; sub u_sub(.x(x)); endmodule
bind sub chk u_chk(.x(x));
EOF
raw b02 'bind to an instance path'                                <<'EOF'
module chk(input logic x); endmodule
module sub(input logic x); endmodule
module t; logic x; sub u_sub(.x(x)); sub u_sub2(.x(x)); bind t.u_sub chk u_chk(.x(x)); endmodule
EOF
raw b03 'checker with a clocking event argument'                  <<'EOF'
checker c1(logic a, b, event clk);
  assert property (@clk a |-> b);
endchecker
module t(input logic clk, a, b); c1 u_c1(a, b, posedge clk); endmodule
EOF
raw b04 'let declaration'                                         <<'EOF'
module t(input logic [7:0] x, y, output logic [7:0] z);
  let max(p, q) = (p > q) ? p : q;
  assign z = max(x, y);
endmodule
EOF
raw b05 'case inside'                                             <<'EOF'
module t(input logic [3:0] s, output logic y);
  always_comb begin
    case (s) inside
      4'b1???: y = 1'b1;
      [4'd2:4'd5]: y = 1'b0;
      default: y = 1'b0;
    endcase
  end
endmodule
EOF
raw b06 'interface clocking block named in a modport'             <<'EOF'
interface bus_if(input logic clk);
  logic v, r;
  clocking drv_cb @(posedge clk); output v; input r; endclocking
  modport drv(clocking drv_cb, input clk);
endinterface
module t(input logic clk); bus_if u_if(.clk(clk)); endmodule
EOF
raw b07 'nested module declaration'                               <<'EOF'
module t(input logic a, output logic y);
  module inner(input logic i, output logic o); assign o = ~i; endmodule
  inner u_inner(.i(a), .o(y));
endmodule
EOF
raw b08 'disable of a block that is not enclosing'                <<'EOF'
module t(input logic clk);
  initial begin
    fork
      begin : worker forever @(posedge clk); end
      begin : killer repeat (3) @(posedge clk); disable worker; end
    join
    $finish;
  end
endmodule
EOF

raw c01 'covergroup: value bins and cross'                        <<'EOF'
module t(input logic clk, input logic [3:0] s, input logic m);
  covergroup cg @(posedge clk);
    cp_s: coverpoint s { bins lo = {[0:3]}; bins hi = {[12:15]}; bins mid[2] = {[4:11]}; }
    cp_m: coverpoint m;
    x: cross cp_s, cp_m;
  endgroup
  cg cg_i = new;
endmodule
EOF
raw c02 'covergroup: transition bins (1 => 2 => 3)'               <<'EOF'
module t(input logic clk, input logic [3:0] s);
  covergroup cg @(posedge clk);
    cp: coverpoint s { bins tr = (1 => 2 => 3); }
  endgroup
  cg cg_i = new;
endmodule
EOF
raw c03 'covergroup: transition with repetition (4 [*2])'         <<'EOF'
module t(input logic clk, input logic [3:0] s);
  covergroup cg @(posedge clk);
    cp: coverpoint s { bins rep = (4 [*2]); }
  endgroup
  cg cg_i = new;
endmodule
EOF
raw c04 'covergroup: goto in transition (1 [-> 2])'               <<'EOF'
module t(input logic clk, input logic [3:0] s);
  covergroup cg @(posedge clk);
    cp: coverpoint s { bins g = (1 [-> 2]); }
  endgroup
  cg cg_i = new;
endmodule
EOF
raw c05 'covergroup: wildcard bins'                               <<'EOF'
module t(input logic clk, input logic [3:0] s);
  covergroup cg @(posedge clk);
    cp: coverpoint s { wildcard bins w = {4'b1??0}; }
  endgroup
  cg cg_i = new;
endmodule
EOF
raw c06 'covergroup: wildcard transition bins'                    <<'EOF'
module t(input logic clk, input logic [3:0] s);
  covergroup cg @(posedge clk);
    cp: coverpoint s { wildcard bins wt = (4'b1??? => 4'b0???); }
  endgroup
  cg cg_i = new;
endmodule
EOF
raw c07 'covergroup: cross with binsof / intersect'               <<'EOF'
module t(input logic clk, input logic [3:0] s, input logic [1:0] m);
  covergroup cg @(posedge clk);
    cp_s: coverpoint s { bins lo = {[0:7]}; bins hi = {[8:15]}; }
    cp_m: coverpoint m;
    x: cross cp_s, cp_m { ignore_bins ig = binsof(cp_s.hi) && binsof(cp_m) intersect {3}; }
  endgroup
  cg cg_i = new;
endmodule
EOF
raw c08 'covergroup: bins with a with-clause'                     <<'EOF'
module t(input logic clk, input logic [3:0] s);
  covergroup cg @(posedge clk);
    cp: coverpoint s { bins even[] = {[0:15]} with (item % 2 == 0); }
  endgroup
  cg cg_i = new;
endmodule
EOF
raw c09 'covergroup: sample() with arguments'                     <<'EOF'
module t(input logic clk, input logic [3:0] s);
  covergroup cg with function sample(logic [3:0] v, bit en);
    cp: coverpoint v iff (en);
  endgroup
  cg cg_i = new;
  always @(posedge clk) cg_i.sample(s, 1'b1);
endmodule
EOF
raw c10 'covergroup: @@ coverage event'                           <<'EOF'
module t(input logic clk, input logic [3:0] s);
  task automatic work(input logic [3:0] v); endtask
  covergroup cg @@(begin work);
    cp: coverpoint s;
  endgroup
  cg cg_i = new;
endmodule
EOF

echo "PROBE  RESULT       CONSTRUCT / first message"
ok=0; bad=0
for f in *.sv; do
  n="${f%.sv}"
  "$VERILATOR_ROOT/bin/verilator" --lint-only --assert --timing -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSED -Wno-UNDRIVEN -Wno-PINMISSING -Wno-MODDUP \
    --top-module t "$f" > "$n.log" 2>&1
  rc=$?
  if [ $rc -eq 0 ]; then
    ok=$((ok+1)); printf "%-6s %-12s %s\n" "$n" "accepted" "$(cat "$n.desc")"
  else
    bad=$((bad+1))
    msg=$(grep -m1 -E '^%Error' "$n.log" | sed -E 's/^%Error(-[A-Z]+)?: [^ ]+ //' | cut -c1-120)
    kind=$(grep -m1 -o -E '^%Error(-[A-Z]+)?' "$n.log" | sed 's/%Error-\?//'); [ -z "$kind" ] && kind="error"
    printf "%-6s %-12s %s\n" "$n" "$kind" "$(cat "$n.desc")  ::  $msg"
  fi
done
echo "accepted: $ok   rejected: $bad   (lint only: accepted means it compiles, not that behaviour was checked)"
