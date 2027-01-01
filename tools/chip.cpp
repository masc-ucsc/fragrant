// Sample the two-Garden workload's progress flags before each active edge.
#include <iostream>

#include "VBootChip.h"

int main() {
  VBootChip dut;
  unsigned reset, stall;
  while (std::cin >> reset >> stall) {
    dut.reset = reset;
    dut.stall = stall;
    dut.clock = 0;
    dut.eval();
    std::cout << +dut.cores << ' ' << +dut.tapped << ' ' << +dut.retired << ' ' << +dut.escaped << ' ' << +dut.failed << '\n';
    dut.clock = 1;
    dut.eval();
  }
  dut.final();
}
