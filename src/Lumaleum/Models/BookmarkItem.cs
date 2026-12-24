using System;

namespace Lumaleum.Models
{
    public sealed class BookmarkItem
    {
        public string Url { get; set; }
        public string Title { get; set; }
        public DateTime CreatedAt { get; set; }

        public BookmarkItem()
        {
            CreatedAt = DateTime.Now;
        }
    }
}
