include config.mk
check:
	@+$(info child=[$(MODE)] files=[$(MAKEFILE_LIST)])$(file >child,$(MODE)):
