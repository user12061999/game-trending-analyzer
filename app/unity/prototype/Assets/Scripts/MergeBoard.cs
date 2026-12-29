namespace RadarPrototype
{
    public sealed class MergeBoard : Board
    {
        public readonly int Target;
        public override string Title => "Xưởng mây";
        public override string Guide => "Ghép hai giọt bằng nhau cạnh dọc hoặc ngang. Có thể dời giọt vào ô trống.";
        public override string ScoreLabel => "Lượt";
        public override string ToolLabel => "Tưới đảo  ·  Giao giọt " + Target;
        public override bool ToolReady => System.Array.IndexOf(cells, Target) >= 0;

        public MergeBoard(bool variantB, int level) : base(variantB ? 5 : 4, variantB ? 5 : 4)
        {
            Target = 8 << (level - 1);
            // Same supply in A and B. The first two cells are a legal opening pair.
            for (int i = 0; i < 16; i++) cells[i] = i < 8 ? 1 : i < 12 ? 2 : 4;
            Shuffle(2, Count, 271 + level);
        }

        public override bool TryMove(int from, int to)
        {
            if (Finished || !CanSelect(from)) return false;
            if (to == Tray)
            {
                if (cells[from] != Target) return false;
                Finished = true;
            }
            else
            {
                if (!Inside(to) || from == to) return false;
                if (cells[to] != 0)
                {
                    int distance = System.Math.Abs(from / Width - to / Width) + System.Math.Abs(from % Width - to % Width);
                    if (distance != 1 || cells[to] != cells[from] || cells[to] >= Target) return false;
                }
                cells[to] += cells[from];
            }
            cells[from] = 0;
            Score = ++Turns;
            return true;
        }

        public override bool UseTool() => TryMove(System.Array.IndexOf(cells, Target), Tray);
    }
}
