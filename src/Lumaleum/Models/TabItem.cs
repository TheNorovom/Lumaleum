using System;

namespace Lumaleum.Models
{
    public sealed class TabItem
    {
        public string Id { get; set; }
        public string Title { get; set; }
        public string Url { get; set; }
        public string ScreenshotUrl { get; set; }
        public bool IsActive { get; set; }
        public DateTime LastVisited { get; set; }

        public TabItem()
        {
            Id = Guid.NewGuid().ToString("N");
            Title = "Новая вкладка";
            Url = string.Empty;
            LastVisited = DateTime.Now;
        }
    }
}
