 * Bellard's algorithm
SDATA   EQU     $8000
SSTAT   EQU     $8001
DISP    EQU     $8002
DELAY   EQU     $4000

        ORG     $0100


* Term bits function
* Inputs d, E, P -- suffixed _IN
TRMBTS 	LDAA	P_IN
	ADDA	E_IN
	STAA	COUNT
	
	
* Jump if COUNT is negative, return zero
	BLT	RET_0 

* If d is 1, shift count times and return
	LDAA #$0001
* TODO: add actual check if d is 1 here
	LDX COUNT
X_LP_1	DEX
	ASLA
* TODO: add check if X is zero here
	BGT X_LP_1	

RET_RL1	STAA TERMBITS_OUT
	RTS


RET_0	CLRA
	STAA	TERMBITS_OUT
	RTS


* Main loop of function

* Clear A and init TERMBITS_OUT
	CLRA
	STAA TERMBITS_OUT

	LDX COUNT
	LDAB #$0001	R
* Quick check if count is 0 before running the loop	
	CPX #$0000,X
	BEQ RET

X_LP_2	ASLB
	DEX
	STAB R
	TBA
	SUB A R
	
* If r>=d, subtract d from r and append "1"
	BGE SUB_R_D 
		
* else append "0"
	CLC
	ROLA	
	JMP X_LP_2

SUB_R_D	SUB B d_IN
	STAB R
	SEC
	ROLA
	JMP_LP_2
	


* TODO: check term_bits return
RET 	NOP
