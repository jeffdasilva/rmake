.LIBPATTERNS := backup-%.a
.PHONY: setup all
setup: ; @$(eval .LIBPATTERNS := unavailable-%.a preferred-%.a backup-%.a)$(info publication=late):
all: -lrmake_m3_token
	@$(info selected=[$<][$^]):
