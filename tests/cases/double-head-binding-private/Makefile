parent peer &:: first ; @$(shell exit 7):
parent peer &:: child ; @$(info later=[$(.SHELLSTATUS)]):
first: ; @:
child: ; @$(eval parent: private override .SHELLSTATUS += tail)$(info child=[$(.SHELLSTATUS)|$(origin .SHELLSTATUS)]):
all: parent ; @:
