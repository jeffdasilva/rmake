.POSIX:
$(info inner flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) cc=[$(CC)]/$(origin CC) frame=[$(FRAME)] list=[$(MAKEFILE_LIST)])
