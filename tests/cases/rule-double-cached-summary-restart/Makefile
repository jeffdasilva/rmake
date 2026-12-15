$(shell touch -d @1500000000 input late; touch -d @1550000000 config.mk)
include config.mk
-include version.mk
ifeq ($(MAKE_RESTARTS),)
version.mk:
	@printf "VERSION := v2\n" > $@
endif
$(info read=[$(MAKE_RESTARTS)] list=[$(MAKEFILE_LIST)] loaded=[$(COLOR)] version=[$(VERSION)])
config.mk:: input
config.mk:: late
	@$(info run=[$@] changed=[$?])echo late >> activity
