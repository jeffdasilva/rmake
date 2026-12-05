.SUFFIXES: .cfg/marker .end
.cfg/marker:
fallback: ; @printf 'fallback\n'
$(info selected=[$(.DEFAULT_GOAL)] level=[$(MAKELEVEL)])
