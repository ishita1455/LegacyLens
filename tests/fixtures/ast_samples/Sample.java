import java.util.List;
import java.io.File;

public class Animal {

    private String name;

    public Animal(String name) {
        this.name = name;
    }

    public String speak() {
        return "...";
    }
}

class Dog extends Animal implements Runnable {

    public Dog(String name) {
        super(name);
    }

    public String bark(String sound, int volume) {
        String result = formatSound(sound, volume);
        return result;
    }

    public void run() {
        bark("woof", 5);
    }
}
