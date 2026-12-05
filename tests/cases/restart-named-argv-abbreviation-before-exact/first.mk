$(info first restart=[$(MAKE_RESTARTS)] list=[$(MAKEFILE_LIST)])
ifndef FIRST_READ
FIRST_READ := yes
include generated.mk
generated.mk:;@printf 'READY := yes\n' > generated.mk
all:;@printf 'goal ready=[%s] second=[%s] list=[%s]\n' '$(READY)' '$(SECOND)' '$(MAKEFILE_LIST)' > result
endif
