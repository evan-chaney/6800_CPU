* Bellard's algorithm
SDATA   EQU     $8000
SSTAT   EQU     $8001
DISP    EQU     $8002
DELAY   EQU     255
DIGITS	EQU	0003
GUARD	EQU	0005
        ORG     $0100

* Beginning of the PI Digits function
PI_DIG 	CLRA

*	LDS	#PI_DIG
	LDAB	#DIGITS
	STAB	DIGIT_OUT_CNT		
* Calculate P, shift B left and add to A
* A is P and B is P+1
	ASLB
	ROLA	
	ASLB
	ROLA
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
	ADDB	#$0002
	ADCA	#$00
* Bail out if the top half is not zero
	TSTA	
	BEQ	P_TOP
	BMI	P_CONT
	JMP	P_TOP
	
P_CONT	JMP		P_END
	

* (d4, base-1,-1)					
P_TOP		LDAA	D4
		LDAB	D4+1
		STAA	d_IN
		STAB	d_IN+1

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
		ADCA	#0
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
		ADDB	#2	
		ADCA	#$0000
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
		ADCA	#0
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
		ADCA	#0000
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
		ADCA	#0000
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
		ADCA	#0000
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



* Increment D4
		LDAA	D4
		LDAB	D4+1
		ADDB	#0004
		ADCA	#0000
		STAA	D4
		STAB	D4+1
* Increment D10
		LDAA	D10
		LDAB	D10+1
		ADDB	#0010
		ADCA	#0000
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
	
* TODO: do fraction shifts to format numbers for the display

P_END	JSR		DSP_FM	
P_END_L	LDAA		0100
* Infinite loop at the end here
END_HANG	SUBA	#0000
		BNE	END_HANG		
		BEQ	P_END_L

	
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
		LDAA	TOTAL+2
		EORB	SIGN
		BEQ	PRC_TB2
	
* If N_ODD and SIGN are the same
		ADDA 	TERMBITS_OUT+2
		STAA	TOTAL+2
* Also increase the top half of TOTAL if carry is set	
		LDAA	TOTAL+1
		ADCA	TERMBITS_OUT+1
		STAA	TOTAL+1
		LDAA	TOTAL
		ADCA	TERMBITS_OUT
		STAA	TOTAL
		RTS

* If N_ODD and SIGN are different
PRC_TB2	NOP 
		SUBA	TERMBITS_OUT+2

		STAA	TOTAL+2
		LDAA	TOTAL+1
		SBCA	TERMBITS_OUT+1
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
		LDAA	d_IN
		TSTA
* If d_IN high byte isn't zero then the entire thing cannot be 1
		BNE 	TMB_ST1
		LDAB 	#0001
* check the low byte
		CMPB 	d_IN+1
		BNE	TMB_ST1
* Jump down to Termbits start1 if d is not 1
		LDX	COUNT
		LDAA	#$0000
		STAA	TERMBITS_OUT
X_LP_1		CPX	#$0000
		BEQ	RET_RL1
		DEX
		ASLB
		ROLA	
		ROL		TERMBITS_OUT
		JMP 	X_LP_1	
	
RET_RL1	STAA	TERMBITS_OUT+1	
		STAB 	TERMBITS_OUT+2
		RTS

RET_0	CLRA
		STAA	TERMBITS_OUT
		STAA	TERMBITS_OUT+1
		STAA	TERMBITS_OUT+2
		RTS


* Main loop of function

* Clear A and init TERMBITS_OUT
TMB_ST1		CLRA
		STAA 	TERMBITS_OUT
		STAA 	TERMBITS_OUT+1
		STAA 	TERMBITS_OUT+2

* Loop counter
* Init R as 1
	CLRA
	STAA	R
	LDAB 	#$0001		R+1
* Store R in RAM so that we can nicely load in the loop
	STAB	R+1
	LDX 	COUNT

X_LP_2	LDAA	R
	LDAB	R+1

	CPX	#$0000	
* Quick check if count is 0 before running the loop	
	BEQ 	RET

	ASLB
	ROLA
	DEX
	STAB 	R+1
	STAA	R

* compare R (in A and B) with d_IN
	CMPA	d_IN
* If r>=d, subtract d from r and append "1"
* check B if A passes
	BHI 	SUB_R_D 
	BEQ	CMP_2
	BLS	APP_Z
	
CMP_2	CMPB 	d_IN+1
	BHI 	SUB_R_D 
	BEQ 	SUB_R_D 
		
* else append "0"
APP_Z	LDAA	TERMBITS_OUT+1
	LDAB	TERMBITS_OUT+2
	CLC
	ROLB	
	ROLA	
	ROL		TERMBITS_OUT
	STAA	TERMBITS_OUT+1
	STAB	TERMBITS_OUT+2
	JMP 	X_LP_2

SUB_R_D	SUBB 	d_IN+1
	STAB 	R+1
	SBCA	d_IN
	STAA	R
	LDAA	TERMBITS_OUT+1
	LDAB	TERMBITS_OUT+2
	SEC
	ROLB
	ROLA	
	ROL		TERMBITS_OUT
	STAA	TERMBITS_OUT+1
	STAB	TERMBITS_OUT+2
	JMP 	X_LP_2
	
RET RTS


* Format for display
DSP_FM	NOP
* Clear A and load B
		CLRA
* Init FMT_WORK_2 as 0000
		STAA	FMT_WORK_2
*** The chain of comments below this are all
*** for shifting by P bits, but since P is 8 for now we're
*** just going to copy TOTAL straight into A instead of rolling
*** P bits
*		LDAB 	TOTAL
*		CLC
*
** Roll out the whole digit (first digit's bits, 
** this is hardcoded at 8 bits currently)
** and roll them to a different register
*		RORB
*		RORA
** Reset Carry flag
*		CLC
*		RORB
*		RORA
** Reset Carry flag
*		CLC
*		RORB
*		RORA
** Reset Carry flag
*		CLC
*		RORB
*		RORA
** Reset Carry flag
*		CLC
*		RORB
*		RORA
** Reset Carry flag
*		CLC
*		RORB
*		RORA
** Reset Carry flag
*		CLC
*		RORB
*		RORA
** Reset Carry flag
*		CLC
*		RORB
*		RORA
** Reset Carry flag
*		CLC

*** Comment this out if doing P bit roll
		LDAA	TOTAL
* TODO send A to FMT_DC
		STAA	DISP
* Delay
		LDAA	#DELAY
FMT_DLY_0	SUBA	#0001
		BNE	FMT_DLY_0
	
* This LDAA is the number of digits which are output to the display before it quits
		LDAA 	#4
		STAA	FMT_CNT
		CLR	FMT_HALF

DGLOOP		CLR	FMT_WORK_2

* Set X register
		LDX	#TOTAL+2

* Loop here
FMT_L0  	JSR FMT_DC
		DEX

		CPX #TOTAL	
		BNE FMT_L0
		
		LDAA	DIGIT_OUT_CNT
		TSTA
		BEQ	FMT_DNE

		LDAA	FMT_WORK_2
		TST	FMT_HALF
		BNE	FMT_L1

* First digit of the pair, move to the high nibble
		ASLA
		ASLA
		ASLA
		ASLA
		STAA	FMT_PAIR
		LDAA	#1
*		DEC	DIGIT_OUT_CNT		
		STAA	FMT_HALF
		BRA	FMT_L2
FMT_L1		ORAA	FMT_PAIR
		STAA	DISP
* Delay
		LDAA	#DELAY
FMT_DLY_1	SUBA	#0001
		BNE	FMT_DLY_1
				
		
		CLR	FMT_HALF
FMT_L2		DEC	FMT_CNT
		BNE	DGLOOP	
		TST	FMT_HALF	odd count: flush the first digit

		BEQ	FMT_DNE
		
		LDAA	FMT_PAIR
		STAA	DISP
* Delay
		LDAA	#DELAY
FMT_DLY_2	SUBA	#0001
		BNE	FMT_DLY_2



FMT_DNE	RTS



* Format the output as a decimal
* Clobbers A,B,X
FMT_DC  LDAB 0,X
		CLRA	
		CLC

* Do 3 left shifts plus 1 left shift
* 3 lefts
FMT_1  	ASLB
		ROLA
		ASLB
		ROLA
		ASLB
		ROLA
		STAA	FMT_WORK
		STAB	FMT_WORK+1
* 1 left shift
		LDAB 	0,X
		CLRA
		ASLB
		ROLA
* and add
		ADDB FMT_WORK+1
		ADCA FMT_WORK
* now add the carry from the previous byte
		ADDB FMT_WORK_2
		ADCA #$0000

		STAB	0,X
* Write the new carry for the next byte
		STAA	FMT_WORK_2

* Format Done 1
FMT_D1  RTS


* Set all my vars
COUNT	RMB	2
d_IN	RMB	2
R	RMB	2
P	RMB	2
E	RMB	1
E_IN	RMB	2
* TOTAL and TERMBITS_OUT need to be the same size
TOTAL			RMB	3
TERMBITS_OUT	RMB	3
TOTAL_OFFSET	RMB	1
DISP_DATA		RMB 1
DISP_IN			RMB 1
BASE			RMB	2
SIGN			RMB	1
N_ODD			RMB	1
D4				RMB	2
D10				RMB	2
P_INT			RMB	1
FMT_WORK		RMB	2
FMT_WORK_2		RMB	1
FMT_HALF		RMB	1
FMT_CNT  		RMB	1
FMT_PAIR		RMB	1
FMT_WORK_OVER 		RMB 1
DIGIT_OUT_CNT		RMB	1	
DELAY_CNT		RMB	1	
		END	PI_DIG
