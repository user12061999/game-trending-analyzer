using System;

namespace RadarPrototype
{
    // A board owns one run. Coordinates are row-major, with (0,0) at top left.
    public abstract class Board
    {
        public const int Tray = -2;
        public readonly int Width;
        public readonly int Height;
        protected readonly int[] cells;
        public int Count => cells.Length;
        public int Turns { get; protected set; }
        public int Score { get; protected set; }
        public bool Finished { get; protected set; }
        public abstract string Title { get; }
        public abstract string Guide { get; }
        public abstract string ScoreLabel { get; }
        public abstract string ToolLabel { get; }
        public abstract bool ToolReady { get; }
        public abstract bool UseTool();
        public abstract bool TryMove(int from, int to);
        public virtual bool CanSelect(int index) => Inside(index) && cells[index] > 0;
        public int Value(int index) => cells[index];
        protected bool Inside(int i) => i >= 0 && i < Count;

        protected Board(int width, int height, int extra = 0)
        {
            Width = width;
            Height = height;
            cells = new int[width * height + extra];
        }

        protected void Shuffle(int start, int end, int seed)
        {
            var random = new Random(seed);
            for (int i = end - 1; i > start; --i)
            {
                int j = random.Next(start, i + 1);
                (cells[i], cells[j]) = (cells[j], cells[i]);
            }
        }
    }
}
