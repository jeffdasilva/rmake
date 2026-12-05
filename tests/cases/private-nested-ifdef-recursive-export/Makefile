private CHECK := hidden
leaf: private PAYLOAD := target
define choose
ifdef CHECK
unexport PAYLOAD
else
export PAYLOAD
endif
endef
all: leaf
leaf:
	+@$(let LOCAL,present,$(eval $$(eval $$(value choose))))$(info parent=[$(PAYLOAD)])$(MAKE) -rR --no-print-directory -f Child.mk all
