 * Bellard's algorithm
SDATA   EQU     $8000
SSTAT   EQU     $8001
DISP    EQU     $8002
DELAY   EQU     $4000
DIGITS	EQU	$0100
GUARD	EQU	$0064
        ORG     $0100

* Beginning of the PI Digits function
PI_DIG 	LDAA	DIGITS
	LDAB	DIGITS
* Calculate P	
	ASLA
	ASLA
	ASRB
	STAB	P_INT
	SUBA 	P_INT
	ADDA	GUARD
	STAA 	P
* Set total, d4, d10 and base variables
	LDAA	$0000
	STAA	TOTAL
	STAA	BASE
	STAA	N_ODD
	LDAA	$0001
	STAA	D4
	STAA	D10

* While loop
P_LOOP	LDAB	P
	ADDB	BASE
	ADDB	$0002
	BGE	P_END
	
					
	LDAA	D4
	STAA	d_IN
	LDAA	BASE
	SUBA	$0001
* do I need to check for negative here?
	STAA	E_IN
	JSR	TRMBTS	
	LDAB	TERMBITS_OUT
* Check the sign TODO	
	LDDA	$-0001
	

P_END	NOP

* Term bits function
* Inputs d, E, P -- suffixed _IN except for P
* Clobbers X, A, B
TRMBTS 	LDAA	P
	ADDA	E_IN
	STAA	COUNT
	
	
* Jump if COUNT is negative, return zero
	BLT	RET_0 

* If d is 1, shift count times and return
	LDAA 	#$0001
* TODO: add actual check if d is 1 here
	CMPA 	d_IN
	BNE	TMB_ST1
* Jump down to Termbits start1 if d is not 1
	LDX	COUNT
X_LP_1	ASLA
	DEX
	BGT 	X_LP_1	
	JMP	TMB_ST1

RET_RL1	STAA 	TERMBITS_OUT
	RTS


RET_0	CLRA
	STAA	TERMBITS_OUT
	RTS


* Main loop of function

* Clear A and init TERMBITS_OUT
TMB_ST1	CLRA
	STAA TERMBITS_OUT

* Loop counter
	LDX COUNT
	LDAB #$0001	R
* Quick check if count is 0 before running the loop	
X_LP_2	CPX #$0000,X
	BEQ RET

	ASLB
	DEX
	STAB 	R
	CMPB 	d_IN
	
* If r>=d, subtract d from r and append "1"
	BGE 	SUB_R_D 
		
* else append "0"
	CLC
	ROLA	
	JMP 	X_LP_2

SUB_R_D	SUBB 	d_IN
	STAB 	R
	SEC
	ROLA
	STAA	TERMBITS_OUT
	JMP 	X_LP_2
	


* TODO: check term_bits return
RET RTS
