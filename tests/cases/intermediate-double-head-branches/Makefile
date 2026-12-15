%.out: %.mid ; @$(info parent=[$<])cat $<
item.mid:: seed ; @printf 'new\n' > $@
seed: ; @:
item.mid:: gate ; @printf 'later\n' >> $@
gate: ; @:
