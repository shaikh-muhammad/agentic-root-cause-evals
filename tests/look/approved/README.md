# Approved pictures

`make test-look` compares the console with these three, pixel by pixel, inside the test
container on ARM. The app is new each time, its traffic always has the same seed, and its
clock stands still, so only a change in the console can change a picture.

To change them on purpose, run `make look-pictures`, look at all three, and commit them.

## Fleet

![The fleet page](fleet.png)

## Sensor

![The page of one sensor](sensor.png)

## Files

![The files of one sensor](files.png)
