.SECONDEXPANSION:
parent: MAKEOVERRIDES := MARK=target
READ = $(let local,word,$(eval MAKEFLAGS = --silent))$(info read=[$(MARK)|$(origin MARK)])
parent: $$(READ)
parent later: ; @$(info $@=[$(MARK)|$(origin MARK)]):
