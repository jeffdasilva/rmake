$(info reader)
MAKEFLAGS := FIRST:=$$(eval\ MAKEFLAGS\ :=\ --silent)$$(info\ first-mode=[$$(filter\ -O%,$$(MFLAGS))])before --output-sync=none LAST:=$$(info\ last)after
$(info complete-mode=[$(filter -O%,$(MFLAGS))])
