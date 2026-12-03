require(ggplot2)
require(readODS)

data_original <- read_ods("NVC2-testing.ods", sheet="Sheet1")

myplot <- ggplot(data = data_original) +
    theme_linedraw() +
    theme(
        axis.title = element_text(size = 20),
        axis.text = element_text(size = 16)
    ) +
    xlim(0, 275) + 
    ylim(-5.0, -4.25) +
    xlab("Current (mA)") +
    ylab("Voltage (V)") +
    geom_point(mapping = aes(x = I, y = V))

print(myplot)
ggsave("NVC2-IV.png", myplot, width = 1200, height = 800, units = "px", dpi = 150)
