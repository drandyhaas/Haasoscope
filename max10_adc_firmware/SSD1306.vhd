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

-- The start-up screen, shown until the first event is read out (Source = 0): pong, drawn by oledball.v (it replaced the
-- "Haasoscope" text in v33). FrameEnd is high for a clock after each frame, so the game moves on.
component oledball
	port(clk: in std_logic; addr: in std_logic_vector(9 downto 0); frameend: in std_logic; pix: out std_logic_vector(7 downto 0));
end component;
signal BallPix: std_logic_vector(7 downto 0);
signal FrameEnd: std_logic := '0';
signal MemAddrV: std_logic_vector(9 downto 0);

type PStates is (Init, Draw);
type SStates is (BusyWaitA, BusyWaitB, Writing, Done);

signal SPISt: SStates := Done;
signal PSt: PStates := Init;
signal PInstr: unsigned(7 downto 0);
signal MemAddr: unsigned(9 downto 0);

begin
	MemAddrV <= std_logic_vector(MemAddr);
	ball: oledball port map(clk => Clk, addr => MemAddrV, frameend => FrameEnd, pix => BallPix);

	process(Clk, Rst, Bsy, Source,MemAddr) -- ACH added MemAddr
	begin
		MADDR <= std_logic_vector(MemAddr);
		
		if(Rst = '0') then
			PSt <= Init;
			SPISt <= Done;
			PInstr <= (others => '0');
		elsif(rising_edge(Clk)) then
			FrameEnd <= '0';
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
					
					if (Source = '0') then PDO <= BallPix;					
					else PDO <= MemDI;
					end if;
					
					Trig <= '1';
					SPISt <= BusyWaitA;
				elsif(SPISt = BusyWaitA) then
					if(Bsy = '1') then
						if (MemAddr = 0) then FrameEnd <= '1'; end if; -- (the frame's last byte has gone out)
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
