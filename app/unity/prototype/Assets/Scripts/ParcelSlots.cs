using System.Collections.Generic;

namespace RadarPrototype
{
    public sealed class ParcelSlots : Board
    {
        private readonly Stack<(int from, int to)> history = new Stack<(int, int)>();
        public override string Title => "Kho chuyển phát";
        public override string Guide => "Đưa mỗi kiện về cột cùng chữ. Dùng ô tạm bên dưới để đổi chỗ.";
        public override string ScoreLabel => "Hoàn tác";
        public override string ToolLabel => "Hoàn tác lượt cuối";
        public override bool ToolReady => !Finished && history.Count > 0;
        public int MainCount => Width * Height;

        public ParcelSlots(bool variantB, int level) : base(2 + level, 2, variantB ? 2 : 1)
        {
            for (int i = 0; i < MainCount; i++) cells[i] = i % Width + 1;
            // Always put a misplaced parcel in the first column.
            (cells[0], cells[1]) = (cells[1], cells[0]);
            Shuffle(1, MainCount, 42 + level);
        }

        public override bool TryMove(int from, int to)
        {
            if (Finished || !CanSelect(from) || !Inside(to) || cells[to] != 0) return false;
            if (to < MainCount && cells[from] != to % Width + 1) return false;
            history.Push((from, to));
            cells[to] = cells[from];
            cells[from] = 0;
            Turns++;
            Finished = true;
            for (int i = 0; i < MainCount; i++)
                if (cells[i] != i % Width + 1) { Finished = false; break; }
            return true;
        }

        public override bool UseTool()
        {
            if (!ToolReady) return false;
            var move = history.Pop();
            cells[move.from] = cells[move.to];
            cells[move.to] = 0;
            Score++;
            return true;
        }
    }
}
