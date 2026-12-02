$(warning preload-location)
$(info preload:restart=$(if $(filter undefined,$(origin MAKE_RESTARTS)),0,$(MAKE_RESTARTS)) mark=[$(PRELOAD_MARK)] files=[$(MAKEFILE_LIST)])
