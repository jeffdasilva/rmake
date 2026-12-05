$(info reader)
MAKEFLAGS := FIRST:=$$(eval\ MAKEFLAGS\ :=\ --silent)$$(info\ first)before --output-sync=bad LAST:=$$(info\ last)after
$(info unexpected reader continuation)
