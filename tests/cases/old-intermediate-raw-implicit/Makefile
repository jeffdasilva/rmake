name := $(shell printf 'obj\377')
seed := $(shell touch -d @1600000000 '$(name).h'; touch -d @1600000010 '$(name).o'; touch -d @1600000020 '$(name).c')
.SECONDARY: $(name).h
%.o: %.h
	@printf 'built %s from %s changed=[%s]\n' '$@' '$<' '$?'; printf rebuilt > '$@'
%.h: %.c
	@$(error -o must suppress the header recipe)
