seed := $(shell touch -d @1600000002 all)
.SECONDARY: a
all: a b ; @printf 'new=%s normal=%s repeated=%s order=%s\n' '$?' '$^' '$+' '$|' > seen
a: ; @printf 'a ran\n' > a-seen; printf 'a bytes\n' > a; touch -d @1600000006 a
b: ; @sleep .015; printf 'b bytes\000\377\n' > b; touch -d @1600000005 b
