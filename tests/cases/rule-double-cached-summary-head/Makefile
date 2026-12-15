$(shell touch -d @1500000000 input late; touch -d @1550000000 config.mk)
config.mk:: input
	@$(info run=[$@] changed=[$?])echo input >> activity
config.mk:: late
consume: | config.mk
	@$(info consume=[$^] order=[$|])echo ready > consume
