// Sample the Garden workload's progress flags before each active edge.
#include <iostream>

#include "VBootGarden.h"

int main() {
  VBootGarden dut;
  unsigned reset, stall;
  while (std::cin >> reset >> stall) {
    dut.reset = reset;
    dut.stall = stall;
    dut.clock = 0;
    dut.eval();
    std::cout << +dut.clients << ' ' << +dut.retired << ' ' << +dut.committed << ' ' << +dut.hit << ' ' << +dut.miss << ' ' << +dut.tapped << ' '
              << +dut.fetched << ' ' << +dut.failed << '\n';
    dut.clock = 1;
    dut.eval();
  }
  dut.final();
}
