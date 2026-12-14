$(info recursive child=[$(LABEL)] restart=[$(MAKE_RESTARTS)] level=[$(MAKELEVEL)] mark=[$(MARK)]/$(origin MARK) side=[$(SIDE)]/$(origin SIDE) local=[$(LOCAL_FLAG)]/$(origin LOCAL_FLAG) lex=[$(LEX_FLAG)]/$(origin LEX_FLAG))
.PHONY: child
child:
	@printf 'child=[%s] mark=[%s] side=[%s] local=[%s] lex=[%s]\n' '$(LABEL)' '$(MARK)' '$(SIDE)' '$(LOCAL_FLAG)' '$(LEX_FLAG)' > $(LABEL).txt
