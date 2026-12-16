seed := $(shell touch -d @1600000000 obj.h; touch -d @1600000010 obj.o; touch -d @1600000020 src)
.SECONDARY: obj.h
obj.o: obj.h
	@printf 'built %s from %s changed=[%s]\n' '$@' '$<' '$?'; printf rebuilt > '$@'
obj.h: generated
	@$(error -o must suppress the header recipe)
generated: src
	@printf "generating\n"; printf input > generated
