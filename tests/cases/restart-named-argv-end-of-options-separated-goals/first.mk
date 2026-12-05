$(info read count=[$(MAKE_RESTARTS)] goals=[$(MAKECMDGOALS)] files=[$(MAKEFILE_LIST)])
include generated.mk
generated.mk:;@printf 'READY := yes\n' > generated.mk
--file one -ffirst.mk:;@printf 'goal=[%s] ready=[%s]\n' '$@' '$(READY)' > result
