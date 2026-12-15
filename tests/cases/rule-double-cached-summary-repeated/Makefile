$(shell touch -d @1500000000 input late; touch -d @1550000000 config.mk)
config.mk:: input
config.mk:: late
	@$(info run=[$@] changed=[$?])echo late >> activity
