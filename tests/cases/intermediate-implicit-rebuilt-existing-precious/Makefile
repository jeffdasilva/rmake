$(shell printf "before\n" > leaf.out; printf "source\n" > leaf.in; touch -d @1600000001 leaf.out; touch -d @1600000002 leaf.in)
all: child ; @:
child: leaf.out ; @:
.INTERMEDIATE: child leaf.out
.PRECIOUS: leaf.out
%.out: %.in ; @cp "$<" "$@"; printf rebuilt > rebuilt
