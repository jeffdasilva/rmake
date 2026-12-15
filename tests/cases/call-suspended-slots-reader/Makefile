mode = $(if $(2),$(2),default)
define configure
$(eval build: MODE := $$(call mode,compile))
$(info outer=[$(2)])
endef
$(call configure,host,debug)
build: ; @$(info mode=[$(MODE)]):
