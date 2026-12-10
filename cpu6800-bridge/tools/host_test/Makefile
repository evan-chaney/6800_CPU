# Builds the bridge's pure-C protocol logic for the host and runs it against
# the Python 6800 simulator (u6800/).  Usage: make test U6800=../../../6800_microcode_bootrom/u6800
U6800 ?= ../../../6800_microcode_bootrom/u6800
SRC = ../../components/proto/ctrl.c ../../components/loader/loader_sm.c
INC = -I../../components/proto/include -I../../components/loader/include

libbridge_logic.so: $(SRC)
	$(CC) -O1 -Wall -Wextra -Werror -shared -fPIC $(INC) $(SRC) -o $@

test: libbridge_logic.so
	python3 test_loader.py --u6800 $(U6800)

clean:
	rm -f libbridge_logic.so
