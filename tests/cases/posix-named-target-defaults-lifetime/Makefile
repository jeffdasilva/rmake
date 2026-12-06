BEFORE := one  \
 two
$(info before flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) cc=[$(CC)]/$(origin CC) fold=[$(BEFORE)])
local: CFLAGS := held
local: PHASE := $(eval .POSIX:)$(info eager flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) cc=[$(CC)]/$(origin CC)/$(flavor CC) cflags=[$(CFLAGS)]/$(origin CFLAGS))ready
AFTER := one  \
 two
.POSIX:
$(info after flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) cc=[$(CC)]/$(origin CC) fold=[$(AFTER)])
.PHONY: all local unrelated
all: local unrelated
local:
	@$(info local flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) cc=[$(CC)]/$(origin CC)/$(flavor CC) cflags=[$(CFLAGS)]/$(origin CFLAGS) phase=[$(PHASE)]):
unrelated:
	@$(info unrelated flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) cc=[$(CC)]/$(origin CC) cflags=[$(CFLAGS)]/$(origin CFLAGS)):
