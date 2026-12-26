#pragma once
// Experimental opt-in for zero-copy scan-out flip on an unplaced small BAR1 (256 MB firmware window).
// Default stays copy path: `PE_parse_boot_argn("-nvrmflip256")` enables the existing NVAccel flip path
// only when the BAR1 is still unplaced and below 512 MB. Verified at runtime on RTX 2070 (TU106, 256 MB):
// debug.nvaccel_iop_flip=1 gave 1229 zero-copy flips in 20 s with no refusals/timeouts/late frames and
// removed visible tearing (reports/flip256/probe-20261226-021259.txt).
static inline bool nvrmFlipSmallBarAllowed(bool optedIn, bool bar1Placed, unsigned long long bar1MB) {
    return optedIn && !bar1Placed && bar1MB < 512;
}
