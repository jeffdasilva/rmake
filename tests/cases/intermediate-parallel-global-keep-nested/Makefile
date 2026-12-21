.SECONDARY:
all: before .WAIT broken .WAIT owner ; @echo parent
before after owner: ; @echo $@
broken: ; @false
owner: after
