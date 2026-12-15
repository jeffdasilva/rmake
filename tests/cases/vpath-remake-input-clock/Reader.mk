include settings.mk
read:
	@+$(info child=[$(VALUE)] restarts=[$(MAKE_RESTARTS)])$(file >child,$(VALUE)):
