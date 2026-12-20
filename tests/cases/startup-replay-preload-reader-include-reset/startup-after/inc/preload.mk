PRELOAD := after
$(file >>seen,preload|$(or $(MAKE_RESTARTS),0)|$(MAKEFILE_LIST))
