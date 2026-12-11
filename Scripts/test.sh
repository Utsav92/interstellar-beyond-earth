#!/bin/sh
# Build and run the shared-core tests; also builds the dylib used by the RL trainer.
set -e
cd "$(dirname "$0")/.."
mkdir -p build
clang++ -std=c++17 -O2 -Wall -Wextra Core/src/ibe_core.cpp Tests/core_tests.cpp -o build/core_tests
clang++ -std=c++17 -O3 -dynamiclib Core/src/ibe_core.cpp -o build/libibe.dylib
./build/core_tests
