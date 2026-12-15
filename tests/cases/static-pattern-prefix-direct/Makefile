seed.out: ./%.out: %.src
	@$(file >$@,$(if $<,$(file <$<),missing))$(info copied=[$*|$<|$(file <$@)]):
