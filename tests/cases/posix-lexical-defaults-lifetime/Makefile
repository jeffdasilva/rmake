BEFORE := one  \
 two
$(info before flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) cc=[$(CC)]/$(origin CC) fold=[$(BEFORE)])
$(let FRAME,local,$(eval .POSIX:)$(info scoped flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) cc=[$(CC)]/$(origin CC)))
AFTER := one  \
 two
.POSIX:
$(info after flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) cc=[$(CC)]/$(origin CC) fold=[$(AFTER)])
.PHONY: all
all: ; @:
