$(shell touch -d @1500000000 input late; touch -d @1550000000 config.mk)
$(shell touch -d @1650000000 late)
config.mk:: input
config.mk:: late
config.mk:: late
	@$(info run=[$@] changed=[$?])echo late >> activity
consume: config.mk
	@$(info consume=[$^] order=[$|])echo ready > consume
