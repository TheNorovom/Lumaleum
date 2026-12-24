using System;

namespace Lumaleum.Models
{
    public sealed class HistoryItem
    {
        public string Url { get; set; }
        public string Title { get; set; }
        public DateTime VisitedAt { get; set; }

        public string DisplayDate
        {
            get { return VisitedAt.ToString("dd.MM.yyyy HH:mm"); }
        }
    }
}
