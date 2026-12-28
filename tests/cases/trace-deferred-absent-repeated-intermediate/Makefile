seed := $(shell touch -d @1600000002 all)
.INTERMEDIATE: a
all: a a b ; @printf 'new=%s normal=%s repeated=%s order=%s\n' '$?' '$^' '$+' '$|' > seen
a: ; @:
b: ; @sleep .015; printf 'b bytes\000\377\n' > b; touch -d @1600000005 b
