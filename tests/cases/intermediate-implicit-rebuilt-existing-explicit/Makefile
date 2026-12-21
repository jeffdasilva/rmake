$(shell printf "before\n" > leaf.out; printf "source\n" > leaf.in; touch -d @1600000001 leaf.out; touch -d @1600000002 leaf.in)
all: child ; @:
child: leaf.out ; @:
.INTERMEDIATE: child leaf.out
leaf.out: leaf.in ; @cp "$<" "$@"; printf rebuilt > rebuilt
