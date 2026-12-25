"""Values for simulated input devices."""

# Real descriptors are small. A small fake one can equal the interceptor's own
# wake-up pipe, and then the event loop drops the simulated keys.
FAKE_FD = 1_000_031
