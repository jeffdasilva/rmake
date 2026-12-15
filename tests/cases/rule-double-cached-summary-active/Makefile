$(shell touch -d @1500000000 input late; touch -d @1550000000 config.mk)
$(shell touch -d @1650000000 late)
-include config.mk
$(info read=[$(MAKE_RESTARTS)] list=[$(MAKEFILE_LIST)] loaded=[$(COLOR)] version=[$(VERSION)])
config.mk:: input
config.mk:: late
	@$(info run=[$@] changed=[$?])echo late >> activity
