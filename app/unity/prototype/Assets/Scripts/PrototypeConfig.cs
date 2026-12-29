using System;
using UnityEngine;

namespace RadarPrototype
{
    [Serializable]
    public sealed class Trial
    {
        public int ideaId;
        public int planVersion;
        public string mechanic;
        public string metric;
        public string criterion;
        public string[] variants;
        public int levels;
    }

    public sealed class PrototypeConfig : ScriptableObject
    {
        [SerializeField] private Trial trial;
        [SerializeField] private int variant;
        public Trial Trial => trial;
        public string Code => variant == 0 ? "A" : "B";
        public string Label => Code + "   /   " + trial.variants[variant];

        public void Configure(Trial spec, int index)
        {
            trial = spec;
            variant = index;
        }

        public Board CreateBoard(int level)
        {
            if (level < 1 || level > trial.levels) throw new ArgumentOutOfRangeException(nameof(level));
            switch (trial.mechanic)
            {
                case "Merge": return new MergeBoard(variant == 1, level);
                case "Sort": return new ParcelSlots(variant == 1, level);
                case "Block Puzzle": return new TileGrid(variant == 1, level);
                default: throw new NotSupportedException(trial.mechanic);
            }
        }
    }
}
