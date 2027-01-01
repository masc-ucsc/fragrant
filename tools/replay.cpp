// Replay the same arbitration requests as the native Jasmine test.
#include <iostream>

#include "VJasmine.h"

int main() {
  VJasmine dut;
  unsigned reset, valid, accept, rspValid, target, ready;
  while (std::cin >> reset >> valid >> accept >> rspValid >> target >> ready) {
    dut.reset = reset;
    dut.valid = valid;
    dut.accept = accept;
    dut.rspValid = rspValid;
    dut.target = target;
    dut.ready = ready;
    dut.clock = 0;
    dut.eval();
    std::cout << +dut.grant << ' ' << +dut.reply << ' ' << +dut.receive << '\n';
    dut.clock = 1;
    dut.eval();
  }
  dut.final();
}
