.SECONDEXPANSION:
left: X := L
right: X := R
STATUS = $(shell exit $(if $(filter left,$@),7,9))
VIEW = $(info result=[$@|$(X)|$(.SHELLSTATUS)|$|])
left right &:: $$(STATUS) | $$@.first ; @$(VIEW):
left right &:: $$(shell exit 13) | $$@.later ; @$(VIEW):
left.first right.first left.later right.later: ; @$(VIEW):
