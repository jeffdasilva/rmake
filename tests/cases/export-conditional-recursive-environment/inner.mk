ifdef TOKEN
$(info condition=token)
PUBLISHED := visible
else
$(info condition=hidden)
PUBLISHED := hidden
endif
ifdef LOCAL
$(info condition=local)
endif
ifndef ABSENT
$(info condition=absent)
endif
ifdef VISIBLE
$(info condition=visible)
endif
