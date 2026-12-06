$(info outer flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) frame=[$(FRAME)] list=[$(MAKEFILE_LIST)])
include inner.mk
