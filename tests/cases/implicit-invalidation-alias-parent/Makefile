.SECONDEXPANSION:
%.none: $$(info looking=[$$@]) %.missing ; @:
%.one: inputs/copy.none ; @echo selected=[$<]
%.two: inputs/../inputs/copy.none ; @echo selected=[$<]
a.one b.two:
after: a.one ; @:
all: after b.two ; @:
