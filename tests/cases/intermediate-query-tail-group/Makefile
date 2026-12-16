.SECONDARY: topic.mid
all: OWNER = root
trigger topic.in: ; @$(info visit=[$@|$(OWNER)]):
topic.mid: topic.in ; @$(info middle):
all peer &: trigger topic.mid ; @$(info all):
