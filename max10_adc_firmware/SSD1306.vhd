library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity SSD1306 is
	port(
		PDO: out std_logic_vector(7 downto 0);		
		Clk, Rst, Bsy, Source: in std_logic;
		Trig, CD: out std_logic;		
		MADDR: out std_logic_vector(9 downto 0);
		MemDI: in std_logic_vector(7 downto 0)
	);
end SSD1306;

architecture Ar of SSD1306 is
constant AMNT_INSTRS: natural := 27;
constant CONTRAST: std_logic_vector(7 downto 0) := x"0F";
type IAR is array (0 to AMNT_INSTRS-1) of std_logic_vector(7 downto 0);
signal Instrs: IAR := (x"A8", x"3F", x"D3", x"00", x"40", x"A0", x"DA", x"12", x"81", CONTRAST, x"20", x"00", x"21", x"00", x"7F", x"22", x"00", x"07", 
x"A6", --A6 for no invert --A7 for invert
x"DB", x"40", x"A4", x"D5", x"80", x"8D", x"14", x"AF");

-- The start-up screen, shown until the first event is read out (Source = 0): "Haasoscope", in a 5x8 font drawn at
-- twice the size, centred.
-- TextCols: the word's columns, 6 per letter (5, then a blank); bit 0 is the letter's top row, and the lower-case
-- letters sit on row 6, with p's descender on row 7.
constant TEXT_X0: natural := 5; -- the screen column the text starts at: 118 lit columns, centred in 128
type TCOLS is array (0 to 63) of std_logic_vector(7 downto 0);
constant TextCols: TCOLS := (
	x"7F",x"08",x"08",x"08",x"7F",x"00", -- H
	x"20",x"54",x"54",x"54",x"78",x"00", -- a
	x"20",x"54",x"54",x"54",x"78",x"00", -- a
	x"48",x"54",x"54",x"54",x"24",x"00", -- s
	x"38",x"44",x"44",x"44",x"38",x"00", -- o
	x"48",x"54",x"54",x"54",x"24",x"00", -- s
	x"38",x"44",x"44",x"44",x"28",x"00", -- c
	x"38",x"44",x"44",x"44",x"38",x"00", -- o
	x"FC",x"24",x"24",x"24",x"18",x"00", -- p
	x"38",x"54",x"54",x"54",x"18",x"00", -- e
	x"00",x"00",x"00",x"00"); -- (unused)

-- The byte for screen address a, in the layout the waveform display (serialprocessor.v) also uses: a(6..0) is the
-- column from the left, a(9..7) the band of 8 rows from the top, and bit 7 is the band's top row. The text, 16 rows high, fills bands 3 and 4: each letter row is two screen rows, each letter column two
-- screen columns.
function StartScreen(a: unsigned(9 downto 0)) return std_logic_vector is
	variable x: unsigned(6 downto 0);
	variable col: std_logic_vector(7 downto 0);
	variable r: std_logic_vector(7 downto 0) := (others => '0');
begin
	if a(6 downto 0) >= TEXT_X0 and a(6 downto 0) < TEXT_X0+120 then
		x := a(6 downto 0) - TEXT_X0;
		col := TextCols(to_integer(x(6 downto 1)));
		if a(9 downto 7) = "011" then
			for b in 0 to 7 loop r(b) := col(3 - b/2); end loop; -- letter rows 0-3
		elsif a(9 downto 7) = "100" then
			for b in 0 to 7 loop r(b) := col(7 - b/2); end loop; -- letter rows 4-7
		end if;
	end if;
	return r;
end function;


type PStates is (Init, Draw);
type SStates is (BusyWaitA, BusyWaitB, Writing, Done);

signal SPISt: SStates := Done;
signal PSt: PStates := Init;
signal PInstr: unsigned(7 downto 0);
signal MemAddr: unsigned(9 downto 0);

begin
	process(Clk, Rst, Bsy, Source,MemAddr) -- ACH added MemAddr
	begin
		MADDR <= std_logic_vector(MemAddr);
		
		if(Rst = '0') then
			PSt <= Init;
			SPISt <= Done;
			PInstr <= (others => '0');
		elsif(rising_edge(Clk)) then
			if(PSt = Init) then
				CD <= '0';
				if(SPISt = Done) then
					PDO <= (Instrs(to_integer(PInstr)));
					Trig <= '1';
					SPISt <= BusyWaitA;
				elsif(SPISt = BusyWaitA) then
					if(Bsy = '1') then
						PInstr <= PInstr + 1;
						SPISt <= Writing;
						Trig <= '0';
					end if;
				else
					if(Bsy = '0') then
						SPISt <= Done;
						if(PInstr = AMNT_INSTRS) then
							PSt <= Draw;
							PInstr <= (others => '0');
							MemAddr <= b"1111111111";
						end if;
					end if;
				end if;
			else --Draw
				CD <= '1';
				
				if(SPISt = Done) then
					
					--if (MemAddr>150) then PDO <= x"f0";
					--else PDO <= x"55";
					--end if;
					
					if (Source = '0') then PDO <= StartScreen(MemAddr);					
					else PDO <= MemDI;
					end if;
					
					Trig <= '1';
					SPISt <= BusyWaitA;
				elsif(SPISt = BusyWaitA) then
					if(Bsy = '1') then
						MemAddr <= MemAddr - 1;
						PInstr <= PInstr + 1;
						SPISt <= Writing;
						Trig <= '0';
					end if;
				else
					if(Bsy = '0') then SPISt <= Done; end if;
				end if;
			end if;
		end if;
	end process;
end Ar;
