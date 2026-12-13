* Bellard's algorithm
SDATA   EQU     $8000
SSTAT   EQU     $8001
DISP    EQU     $8002
DELAY   EQU     $4000
DIGITS	EQU	0100
GUARD	EQU	0064
        ORG     $0100

* Beginning of the PI Digits function
PI_DIG 	CLRA
	LDS	PI_DIG
	LDAB	#DIGITS
* Calculate P, shift B left and add to A
* A is P and B is P+1
	ASLB
	ADCA	#$00
	ASLB
	ADCA	#$00
	STAA	P
	STAB	P+1

* Calculate the righthand side
	LDAA	#DIGITS
	ASRA
	STAA	P_INT
* Reload P
	LDAA	P
	SUBB	P_INT
	SBCA	#$00
	
	
	ADDB	#GUARD
	ADCA	#$00
	STAA 	P
	STAB	P+1

* Set total, d4, d10 and base variables
	LDAA	#$0000
	STAA	TOTAL
	STAA	TOTAL+1
	STAA	BASE
	STAA	BASE+1
	STAA	N_ODD
	CLRA
	STAA	D4
	STAA	D10
	LDAA	#$0001
	STAA	D4+1
	STAA	D10+1

* While loop, each loop is d,E,sign
* For this sign is written as -1 in comments
* but 0 in variables because it significantly
* simplifies the logic
P_LOOP	LDAA	P
	LDAB	P+1
* I think this shouldn't be here	ADCA	#$00
	ADDB	BASE+1
	ADCA	BASE
	ADCA	#$00
	ADDB	#$0002
	ADCA	#$00
	BLT	P_TOP
	
	JMP	P_END
	

* (d4, base-1,-1)					
P_TOP		LDAA	D4
		LDAB	D4+1
		STAA	d_IN
		STAA	d_IN+1

		LDAA	BASE
		LDAB	BASE+1
		SUBB	#$0001
		SBCA	#$0000
* do I need to check for negative here?
		STAA	E_IN
		STAB	E_IN+1
*Sign 0
		LDAA	#$0000	
		STAA	SIGN

* Process the variables we just set
		JSR 	P_LP_RN	
	
* (d4 + 2, base-6 ,-1)					
		LDAA	D4
		LDAB	D4+1
		ADDB	#0002
		ADCB	#0
		STAA	d_IN
		STAB	d_IN+1
		LDAA	BASE
		LDAB	BASE+1
		SUBB	#$0006
		SBCA	#$0000
* do I need to check for negative here?
		STAA	E_IN
		STAB	E_IN+1
*Sign 0
		LDAA	#$0000	
		STAA	SIGN

* Process the variables we just set
		JSR 	P_LP_RN	

* (d10, base+2,1)					
		LDAA	D10
		LDAB	D10+1
		STAA	d_IN
		STAB	d_IN+1
		LDAA	BASE
		LDAB	BASE+1
		ADDB	#3	
		ADCB	#$0000
* do I need to check for negative here?
		STAA	E_IN
		STAB	E_IN+1
*Sign 0
		LDAA	#$0001
		STAA	SIGN

* Process the variables we just set
		JSR 	P_LP_RN	

* (d10+2, base,-1)					
		LDAA	D10
		LDAB	D10+1
		ADDB	#0002
		ADCB	#0
		STAA	d_IN
		STAB	d_IN+1
		LDAA	BASE
		LDAB	BASE+1
* do I need to check for negative here?
		STAA	E_IN
		STAB	E_IN+1
*Sign 0
		LDAA	#$0000	
		STAA	SIGN

* Process the variables we just set
		JSR 	P_LP_RN	

* (d10+4, base-4,-1)					
		LDAA	D10
		LDAB	D10+1
		ADDB	#0004
		ADCB	#0000
		STAA	d_IN
		STAB	d_IN+1
		LDAA	BASE
		LDAB	BASE+1
		SUBB	#0004
		SBCA	#$0000
* do I need to check for negative here?
		STAA	E_IN
		STAB	E_IN+1

		LDAA	#0000	
		STAA	SIGN

* Process the variables we just set
		JSR 	P_LP_RN	

* (d10+6, base-4,-1)					
		LDAA	D10
		LDAB	D10+1
		ADDB	#0006
		ADCB	#0000
		STAA	d_IN
		STAB	d_IN+1
		LDAA	BASE
		LDAB	BASE+1
		SUBB	#0004
		SBCA	#$0000
* do I need to check for negative here?
		STAA	E_IN
		STAB	E_IN+1
*Sign 0
		LDAA	#$0000	
		STAA	SIGN

* Process the variables we just set
		JSR 	P_LP_RN	

* (d10+8, base-6,1)					
		LDAA	D10
		LDAB	D10+1
		ADDB	#0008
		ADCB	#0000
		STAA	d_IN
		STAB	d_IN+1
		LDAA	BASE
		LDAB	BASE+1
		SUBB	#0006
		SBCA	#$0000
* do I need to check for negative here?
		STAA	E_IN
		STAB	E_IN+1
*Sign 0
		LDAA	#0001
		STAA	SIGN

* Process the variables we just set
		JSR 	P_LP_RN	

* Send total to display
		LDAA	TOTAL+1
		STAA	DISP

* Increment D4
		LDAA	D4
		LDAB	D4+1
		ADDB	#0004
		ADCB	#0000
		STAA	D4
		STAB	D4+1
* Increment D10
		LDAA	D10
		LDAB	D10+1
		ADDB	#0010
		ADCB	#0000
		STAA	D10
		STAB	D10+1
* Decrement BASE
		LDAA	BASE
		LDAB	BASE+1
		SUBB	#0010
		SBCA	#0000
		STAA	BASE
		STAB	BASE+1

* Flip N_ODD by XOR with 0001
		LDAB	N_ODD
		EORB	#$0001		
		STAB	N_ODD

* Go back to the top of the ROW section
		JMP	P_LOOP
	
* TODO write some output

P_END	LDAA	TOTAL+1
		STAA	DISP
		RTS
* This is the end

* P_LOOP Runner
* Immediately dive into another subroutine
P_LP_RN	JSR	TRMBTS	

* Check the sign
* If n_odd is 1 and sign is 1 then total += TERMBITS_OUT
* If n_odd is 0 and sign is 0 (negative) then total -= TERMBITS_OUT

		JSR	PRC_TB
		RTS


* Process Term bits output
* Inputs TERMBITS_OUT, TOTAL
* Clobbers A,B
PRC_TB	LDAB	N_ODD	
		LDAA	TOTAL+1
		EORB	SIGN
		BEQ	PRC_TB2
	
* If N_ODD and SIGN are both one
		ADDA 	TERMBITS_OUT+1
	
		STAA	TOTAL+1
* Also increase the top half of TOTAL if carry is set	
		LDAA	TOTAL
		ADCA	TERMBITS_OUT
		STAA	TOTAL
		RTS

* If N_ODD and SIGN are both zero
PRC_TB2	NOP 
		SUBA	TERMBITS_OUT+1

		STAA	TOTAL+1
		LDAA	TOTAL
		SBCA	TERMBITS_OUT
		STAA	TOTAL
		RTS

* Term bits function
* Inputs d, E, P -- suffixed _IN except for P
* Clobbers X, A, B
TRMBTS 	LDAB	P+1
		LDAA	P
		ADDB	E_IN+1
		ADCA	E_IN	
		STAB	COUNT+1
		STAA	COUNT
	
	
* Jump if COUNT is negative, return zero
		BLT	RET_0 

* If d is 1, shift count times and return
* First check if the top half of d_IN is zero,
* if not don't even bother loading the bottom half
		LDAA	d_IN
		TSTA	
		BNE		TMB_ST1

		LDAA	d_IN+1
		CMPB	#0001
		BNE		TMB_ST1
* Jump down to Termbits start1 if d is not 1
		LDX	COUNT
X_LP_1	ASLA
		DEX
* DEX doesn't set the right flags so we have to do a CPX
		CPX		#0
		BGT 	X_LP_1	
		JMP		TMB_ST1
* RET_RL1 is never actually called, it is just a marker for this
* return path that it falls through to
RET_RL1	STAA 	TERMBITS_OUT+1
		RTS

* TODO decide if TERMBITS needs to be 1 or 2 bytes
RET_0	CLRA
		STAA	TERMBITS_OUT+1
		RTS


* Main loop of function

* Clear A and init TERMBITS_OUT
TMB_ST1		CLRA
		STAA 	TERMBITS_OUT

* Loop counter
	LDX 	COUNT
X_LP_2	LDAB 	#$0001		R
* Quick check if count is 0 before running the loop	
	CPX 	#$0000
	BEQ 	RET

	ASLB
	DEX
	STAB 	R
	CMPB 	d_IN
	
* If r>=d, subtract d from r and append "1"
	BGT 	SUB_R_D 
		
* else append "0"
	LDAB	TERMBITS_OUT
	CLC
	ROLA	
	SBCB	#$0000
	STAA	TERMBITS_OUT+1
	STAB	TERMBITS_OUT
	JMP 	X_LP_2

SUB_R_D	SUBB 	d_IN
	STAB 	R
	LDAB	TERMBITS_OUT
	SEC
	ROLA
	SBCB	#$0000
	STAB	TERMBITS_OUT
	STAA	TERMBITS_OUT+1
	JMP 	X_LP_2
	
RET RTS


* Set all my vars
COUNT	RMB	2
d_IN	RMB	2
R	RMB	1
TERMBITS_OUT	RMB	2
P	RMB	2
E	RMB	1
E_IN	RMB	2
TOTAL	RMB	2
BASE	RMB	2
SIGN	RMB	1
N_ODD	RMB	1
D4		RMB	2
D10		RMB	2
P_INT	RMB	1
		END	PI_DIG
