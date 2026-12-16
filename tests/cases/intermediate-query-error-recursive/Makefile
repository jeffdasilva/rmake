.SECONDARY: bad good
all: OWNER = root
bad: absent ; @$(info bad):
good: ; +@printf 'recursive=[%s|%s]\n' '$@' '$(OWNER)'
all peer &: bad .WAIT good ; @$(info all):
