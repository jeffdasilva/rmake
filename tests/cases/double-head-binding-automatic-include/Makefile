parent peer &:: first ; @:
parent peer &:: child ; @$(info later=[$@|$<]):
first: ; @:
child: ; @$(let NAME,shadow,$(eval include edit.mk)):
all: parent ; @$(eval parent: CHECK := $$(info retained=[$$<|$$(origin <)])):
