.SECONDEXPANSION:
%.none: $$(info looking=[$$@]) %.missing ; @:
%.one: inputs/copy.none ; @echo selected=[$<]
%.two: inputs/./copy.none ; @echo selected=[$<]
a.one b.two:
after: a.one ; @true
all: after b.two ; @:
