using System;
using UnityEngine;

namespace RadarPrototype
{
    public sealed class TileGrid : Board
    {
        private static readonly int[][] Shapes = {
            new[] { 0, 1, 2 }, new[] { 0, 3, 4 }, new[] { 0, 1 }, new[] { 0, 1, 3, 4 },
            new[] { 0, 1, 2, 4 }, new[] { 0, 1, 4, 5 }, new[] { 0, 3, 6, 7 }
        };
        private readonly System.Random random;
        private readonly bool limitRotation;
        private int rotations;
        public Vector2Int[] Piece { get; private set; }
        public override string Title => "Nhà kính";
        public override string Guide => "Kéo khối vào lưới hoặc chạm ô góc trên trái. Lấp kín hàng ngang để thu hoạch.";
        public override string ScoreLabel => "Hàng";
        public override string ToolLabel => limitRotation ? (ToolReady ? "Xoay  ·  còn 1 lần" : "Đã xoay") : "Xoay 90°";
        public override bool ToolReady => !Finished && (!limitRotation || rotations == 0);

        public TileGrid(bool variantB, int level) : base(6, 6)
        {
            random = new System.Random(1337 + level);
            limitRotation = variantB;
            for (int i = 0; i < (level - 1) * 3; i++) cells[(i * 7 + 4) % Count] = 1;
            Next(0);
        }

        private void Next(int shape)
        {
            rotations = 0;
            Piece = Array.ConvertAll(Shapes[shape], i => new Vector2Int(i % 3, i / 3));
            CheckEnd();
        }

        private static Vector2Int[] Rotate(Vector2Int[] piece)
        {
            int maxY = 0;
            foreach (var p in piece) maxY = Math.Max(maxY, p.y);
            return Array.ConvertAll(piece, p => new Vector2Int(maxY - p.y, p.x));
        }

        private bool Fits(int index, Vector2Int[] piece)
        {
            if (!Inside(index)) return false;
            foreach (var p in piece)
                if (index % Width + p.x >= Width || index / Width + p.y >= Height ||
                    cells[index + p.y * Width + p.x] != 0) return false;
            return true;
        }

        public bool Fits(int index) => Fits(index, Piece);

        private void CheckEnd()
        {
            var shape = Piece;
            int orientations = limitRotation ? 2 - rotations : 4;
            for (int turn = 0; turn < orientations; turn++)
            {
                for (int i = 0; i < Count; i++) if (Fits(i, shape)) return;
                shape = Rotate(shape);
            }
            Finished = true;
        }

        public override bool UseTool()
        {
            if (!ToolReady) return false;
            Piece = Rotate(Piece);
            rotations++;
            CheckEnd();
            return true;
        }

        public override bool TryMove(int from, int to)
        {
            if (Finished || !Fits(to)) return false;
            foreach (var p in Piece) cells[to + p.y * Width + p.x] = 1;
            Turns++;
            for (int i = 0; i < Count; i += Width)
            {
                if (Array.IndexOf(cells, 0, i, Width) >= 0) continue;
                Array.Clear(cells, i, Width);
                Score++;
            }
            Next(random.Next(Shapes.Length));
            return true;
        }
    }
}
